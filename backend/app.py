import ast
import os
import time
import re
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Depends, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import inspect
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from .agent import EHRQueryAgent
from .cache import get_cache_manager
from .auth import get_current_user, verify_password, create_access_token

from .auth import get_current_user, verify_password, create_access_token, get_password_hash

# Initialize demo user registry mapping usernames to password hashes, roles, and security contexts
DEMO_USERS = {
    "admin": {
        "password_hash": get_password_hash(os.environ.get("ADMIN_PASSWORD", "admin123")),
        "role": "admin",
        "attributes": {"tenant_id": "default"}
    },
    "doctor": {
        "password_hash": get_password_hash(os.environ.get("DOCTOR_PASSWORD", "doctor123")),
        "role": "doctor",
        "attributes": {"tenant_id": "tenant_b", "department_id": 1}
    },
    "researcher": {
        "password_hash": get_password_hash(os.environ.get("RESEARCHER_PASSWORD", "researcher123")),
        "role": "researcher",
        "attributes": {"tenant_id": "default"}
    }
}

# Add alias for custom administrator username if configured in environment
admin_env_username = os.environ.get("ADMIN_USERNAME")
if admin_env_username and admin_env_username != "admin":
    DEMO_USERS[admin_env_username] = {
        "password_hash": get_password_hash(os.environ.get("ADMIN_PASSWORD", "admin123")),
        "role": "admin",
        "attributes": {"tenant_id": "default"}
    }

def get_select_columns(sql: str) -> list:
    """Helper to parse raw select columns from an SQL query."""
    if not sql:
        return []
    cleaned = " ".join(sql.split())
    select_match = re.search(r"SELECT\s+(.*?)\s+FROM", cleaned, re.IGNORECASE)
    if not select_match:
        return []
    select_clause = select_match.group(1)
    
    cols = []
    current = []
    paren_depth = 0
    for char in select_clause:
        if char == '(':
            paren_depth += 1
        elif char == ')':
            paren_depth -= 1
        
        if char == ',' and paren_depth == 0:
            cols.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    cols.append("".join(current).strip())
    
    resolved = []
    for col in cols:
        parts = re.split(r'\bAS\b', col, flags=re.IGNORECASE)
        if len(parts) > 1:
            expr = parts[0].strip()
        else:
            parts = col.split()
            if len(parts) > 1 and parts[-1].isidentifier():
                expr = " ".join(parts[:-1]).strip()
            else:
                expr = col.strip()
        resolved.append(expr)
    return resolved

def apply_policy_masking(parsed_data, sql_query, user_context, agent):
    """Dynamic domain-agnostic masking based on user role and semantic layer policies."""
    if not agent or not agent.semantic_layer:
        return parsed_data
        
    role = user_context.get("role", "researcher")
    policies = agent.semantic_layer.get_security_policies()
    role_policy = policies.get("roles", {}).get(role, {})
    
    if role_policy.get("clearance") == "unrestricted":
        return parsed_data
        
    # If no data or not a collection, return as-is
    if not parsed_data or not isinstance(parsed_data, list):
        return parsed_data

    # Identify queried tables
    queried_tables = []
    for entity_name, details in agent.semantic_layer.entities.items():
        tbl = details.get("table_name")
        if tbl and re.search(r"\b" + re.escape(tbl) + r"\b", sql_query, re.IGNORECASE):
            queried_tables.append(tbl)
            
    # Extract select columns & match classifications
    select_columns_raw = []
    if sql_query:
        cleaned = " ".join(sql_query.split())
        select_match = re.search(r"SELECT\s+(.*?)\s+FROM", cleaned, re.IGNORECASE)
        if select_match:
            select_clause = select_match.group(1)
            current = []
            paren_depth = 0
            for char in select_clause:
                if char == '(':
                    paren_depth += 1
                elif char == ')':
                    paren_depth -= 1
                if char == ',' and paren_depth == 0:
                    select_columns_raw.append("".join(current).strip())
                    current = []
                else:
                    current.append(char)
            select_columns_raw.append("".join(current).strip())

    col_classifications_map = {}
    col_classifications = []
    
    for col in select_columns_raw:
        if not col:
            continue
        parts = re.split(r'\bAS\b', col, flags=re.IGNORECASE)
        if len(parts) > 1:
            expr = parts[0].strip()
            alias = parts[1].strip().strip('`"\'')
        else:
            space_parts = col.split()
            if len(space_parts) > 1 and space_parts[-1].isidentifier():
                expr = " ".join(space_parts[:-1]).strip()
                alias = space_parts[-1].strip().strip('`"\'')
            else:
                expr = col.strip()
                alias = None
                
        expr_clean = expr.split('.')[-1].strip('`"\'')
        alias_clean = alias.split('.')[-1].strip('`"\'') if alias else None
        
        classification = None
        for tbl in queried_tables:
            classification = agent.semantic_layer.get_column_classification(tbl, expr_clean)
            if classification:
                break
                
        col_classifications.append((expr_clean, classification))
        
        for key in [expr, expr_clean, alias, alias_clean]:
            if key:
                col_classifications_map[key.lower()] = classification

    # Evaluate ABAC policy if configured for this role
    abac_policies = role_policy.get("abac_policies", [])
    active_abac = None
    for policy in abac_policies:
        ent_context = policy.get("entity_context")
        ent_tbl = agent.semantic_layer.get_table_name(ent_context)
        if ent_tbl in queried_tables:
            active_abac = policy
            break
            
    abac_passed = True
    abac_pairs = []
    if active_abac:
        if "attribute_matches" in active_abac and isinstance(active_abac["attribute_matches"], list):
            abac_pairs = active_abac["attribute_matches"]
        elif "attribute_match" in active_abac:
            abac_pairs = [active_abac["attribute_match"]]

        for pair in abac_pairs:
            u_attr = pair["user_attribute"]
            u_val = user_context.get("attributes", {}).get(u_attr)
            d_col = pair["db_column"]

            d_col_idx = -1
            for idx, (col_part, _) in enumerate(col_classifications):
                if col_part.lower() == d_col.lower():
                    d_col_idx = idx
                    break

            if d_col_idx == -1:
                filter_pattern = rf"\b{re.escape(d_col)}\b\s*=\s*['\"]?{re.escape(str(u_val))}['\"]?"
                in_pattern = rf"\b{re.escape(d_col)}\b\s+in\s*\(\s*['\"]?{re.escape(str(u_val))}['\"]?\s*\)"
                if not (re.search(filter_pattern, sql_query, re.IGNORECASE) or re.search(in_pattern, sql_query, re.IGNORECASE)):
                    abac_passed = False
                    break

    # Keep legacy single-pair variables for tuple/list row indexing
    db_col = abac_pairs[0]["db_column"] if abac_pairs else ""
    user_attr_val = user_context.get("attributes", {}).get(abac_pairs[0]["user_attribute"]) if abac_pairs else None
    db_col_idx = -1
    if db_col:
        for idx, (col_part, _) in enumerate(col_classifications):
            if col_part.lower() == db_col.lower():
                db_col_idx = idx
                break

    # Perform dynamic masking on rows
    masked_data = []
    
    def apply_mask(val, classification, row_abac_passed):
        if val is None:
            return None
            
        masking_rules = role_policy.get("masking_rules", {})
        rule = masking_rules.get(classification)
        
        # ABAC Fallback Check
        if not row_abac_passed and active_abac and classification in ["pii_name", "pii_dob", "pii_phone", "pii_email"]:
            rule = active_abac.get("fallback_action")
            if rule == "mask":
                rule = "mask_name" if classification == "pii_name" else f"mask_{classification.split('_')[-1]}"
                
        if not rule:
            return val
            
        val_str = str(val)
        if rule == "mask_name":
            parts = val_str.split()
            masked_parts = []
            for p in parts:
                if len(p) > 1:
                    masked_parts.append(p[0] + "*" * (len(p) - 1))
                else:
                    masked_parts.append(p)
            return " ".join(masked_parts)
        elif rule == "mask_phone":
            return "***-***-****"
        elif rule == "mask_email":
            if "@" in val_str:
                u, d = val_str.split("@", 1)
                mu = u[0] + "***" if len(u) > 1 else "u***"
                return f"{mu}@***.com"
            return "e***@***.com"
        elif rule == "mask_dob":
            return "****-**-**"
        elif rule == "redact":
            return "[RESTRICTED]"
        elif rule == "hash_sha256":
            import hashlib
            salt = os.environ.get("PII_HASH_SALT", "nl2sql_enterprise_salt")
            digest = hashlib.sha256(f"{salt}:{val_str}".encode("utf-8")).hexdigest()[:16]
            return f"HASH_{digest}"
        return val

    for row in parsed_data:
        row_abac_passed = abac_passed
        
        # If parsed_data is list of dicts
        if isinstance(row, dict):
            if active_abac and abac_pairs:
                for pair in abac_pairs:
                    d_col_l = pair["db_column"].lower()
                    u_val = user_context.get("attributes", {}).get(pair["user_attribute"])
                    for k, v in row.items():
                        clean_k = k.split('.')[-1].strip('`"\'').lower()
                        if clean_k == d_col_l:
                            if str(v) != str(u_val):
                                row_abac_passed = False
                            break
            
            new_row = {}
            for k, v in row.items():
                classification = col_classifications_map.get(k.lower())
                if not classification:
                    # Fallback to direct lookup
                    clean_k = k.split('.')[-1].strip('`"\'').lower()
                    classification = col_classifications_map.get(clean_k)
                if not classification:
                    clean_k = k.split('.')[-1].strip('`"\'')
                    for tbl in queried_tables:
                        classification = agent.semantic_layer.get_column_classification(tbl, clean_k)
                        if classification:
                            break
                new_row[k] = apply_mask(v, classification, row_abac_passed)
            masked_data.append(new_row)
            
        # If parsed_data is list of lists/tuples
        elif isinstance(row, (list, tuple)):
            row_list = list(row)
            if active_abac and db_col_idx != -1 and db_col_idx < len(row_list):
                if str(row_list[db_col_idx]) != str(user_attr_val):
                    row_abac_passed = False
                    
            for idx in range(len(row_list)):
                if idx < len(col_classifications):
                    _, classification = col_classifications[idx]
                    row_list[idx] = apply_mask(row_list[idx], classification, row_abac_passed)
            masked_data.append(tuple(row_list) if isinstance(row, tuple) else row_list)
        else:
            masked_data.append(row)
            
    return masked_data

ALLOWED_ORIGINS = [origin.strip() for origin in os.environ.get("ALLOWED_ORIGINS", "*").split(",") if origin.strip()]

# Initialize rate limiter
is_testing = os.environ.get("TESTING", "false").lower() == "true"
limiter = Limiter(key_func=get_remote_address, enabled=not is_testing)

@asynccontextmanager
async def lifespan(app_instance: FastAPI):
    # Start background governance daemons when not in unit test mode
    if not is_testing:
        interval = int(os.environ.get("GOVERNANCE_SCAN_INTERVAL_SECONDS", "300"))
        if audit_daemon:
            audit_daemon.start_background(interval_seconds=interval)
        if kpi_service and agent:
            kpi_service.start_background(agent.engine, interval_seconds=interval)
    yield
    if audit_daemon:
        audit_daemon.stop()
    if kpi_service:
        kpi_service.stop()


def _load_app_version() -> str:
    """Reads the canonical semantic version from the repository VERSION file."""
    version_path = Path(__file__).resolve().parent.parent / "VERSION"
    if version_path.exists():
        text = version_path.read_text(encoding="utf-8").strip()
        if text:
            return text
    return "1.0.0"


APP_VERSION = _load_app_version()

app = FastAPI(
    title="EHR SQL Agent API",
    description="API server for natural language querying of EHR data using LangGraph and LangChain.",
    version=APP_VERSION,
    lifespan=lifespan,
)

# Enable CORS (restricted to ALLOWED_ORIGINS)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Initialize cache manager (defaults to 1 hour TTL)
try:
    cache_manager = get_cache_manager(ttl_seconds=3600)
except Exception as e:
    print(f"Error initializing cache manager: {e}")
    cache_manager = None

# Initialize agent
try:
    agent = EHRQueryAgent(cache_manager=cache_manager)
except Exception as e:
    print(f"Error initializing agent: {e}")
    agent = None

# Initialize cryptographic audit ledger
try:
    from .audit_ledger import AuditLedger
    from .governance_daemon import AuditVerificationDaemon, KPIMonitorService
    from .spaces import GenieSpaceManager
    from .dashboards import DashboardManager
    from .connectors import ConnectorRegistry
    from .federated_engine import FederatedComputeEngine
    from .worker import DistributedTaskQueue
    from .llm_gateway import ModelGateway
    from .ws_hub import DashboardWSHub
    audit_ledger = AuditLedger()
    audit_daemon = AuditVerificationDaemon(audit_ledger)
    kpi_service = KPIMonitorService()
    space_manager = GenieSpaceManager()
    dashboard_manager = DashboardManager()
    connector_registry = ConnectorRegistry()
    federated_compute = FederatedComputeEngine()
    task_queue = DistributedTaskQueue()
    model_gateway = ModelGateway()
    ws_hub = DashboardWSHub()
    if agent:
        agent.model_gateway = model_gateway
except Exception as e:
    print(f"Error initializing audit ledger: {e}")
    audit_ledger = None
    audit_daemon = None
    kpi_service = None
    space_manager = None
    dashboard_manager = None
    connector_registry = None
    federated_compute = None
    task_queue = None
    model_gateway = None


class QueryRequest(BaseModel):
    question: str
    thread_id: str | None = None
    skip_clarification: bool = False
    deep_research: bool = False
    space_id: str | None = None


class FeedbackRequest(BaseModel):
    thread_id: str
    question: str
    sql_query: str
    rating: int  # 1 for up, -1 for down
    comment: str | None = None


class LoginRequest(BaseModel):
    username: str
    password: str


class OverrideRequest(BaseModel):
    question: str
    corrected_sql: str
    username: str | None = None



@app.post("/api/auth/token")
@limiter.limit("100/minute")
def login(request: Request, login_req: LoginRequest):
    """Authenticate credentials and return a signed JWT token with role claims."""
    print(f"\n[Auth Debug] Attempt: username='{login_req.username}'")
    
    if login_req.username not in DEMO_USERS:
        raise HTTPException(
            status_code=401,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    user_info = DEMO_USERS[login_req.username]
    match = verify_password(login_req.password, user_info["password_hash"])
    print(f"[Auth Debug] Match result: {match}")
    if not match:
        raise HTTPException(
            status_code=401,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    # Inject username, role, and ABAC attributes into JWT payload
    access_token = create_access_token(data={
        "sub": login_req.username,
        "role": user_info["role"],
        "attributes": user_info["attributes"]
    })
    return {
        "access_token": access_token,
        "token_type": "bearer"
    }


@app.post("/api/expert-override")
def add_expert_override(req: OverrideRequest, current_user: dict = Depends(get_current_user)):
    """Allows administrators/experts to override or correct a query translation."""
    if not agent:
        raise HTTPException(status_code=500, detail="Database agent is not initialized.")
    
    # Enforce RBAC: Only Admin can add expert overrides
    if current_user.get("role") != "admin":
        raise HTTPException(
            status_code=403, 
            detail="Access denied: Only Administrators can create expert query overrides."
        )
        
    if not req.question.strip() or not req.corrected_sql.strip():
        raise HTTPException(status_code=400, detail="Question and corrected SQL cannot be empty.")
    
    try:
        agent.override_store.set_override(req.question, req.corrected_sql, username=req.username)
        if cache_manager:
            import hashlib
            q_hash = hashlib.sha256(req.question.lower().strip().encode("utf-8")).hexdigest()
            cache_manager.delete(q_hash)
            for t in ["tenant_b", "default"]:
                t_src = f"{req.question.lower().strip()}:{t}"
                t_hash = hashlib.sha256(t_src.encode("utf-8")).hexdigest()
                cache_manager.delete(t_hash)
        return {"success": True, "message": "Expert query override recorded."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class SemanticLayerConfigPayload(BaseModel):
    version: str
    entities: dict
    relationships: list
    metrics: dict
    security_policies: dict
    few_shot_examples: list = []


@app.get("/api/config/semantic-layer")
def get_semantic_layer_config(current_user: dict = Depends(get_current_user)):
    """Retrieves the current semantic layer configuration alongside database table/column metadata."""
    if current_user.get("role") != "admin":
        raise HTTPException(
            status_code=403,
            detail="Access denied: Only Administrators can view configuration settings."
        )
    
    if not agent:
        raise HTTPException(status_code=500, detail="Database agent is not initialized.")
        
    try:
        import yaml
        base_dir = os.path.dirname(os.path.abspath(__file__))
        yaml_path = os.path.join(base_dir, "semantic_layer.yaml")
        with open(yaml_path, "r", encoding="utf-8") as f:
            config_data = yaml.safe_load(f)
            
        inspector = inspect(agent.engine)
        db_metadata = {}
        for table_name in agent.db.get_usable_table_names():
            columns = [col["name"] for col in inspector.get_columns(table_name)]
            db_metadata[table_name] = columns
            
        return {
            "success": True,
            "config": config_data,
            "db_metadata": db_metadata
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/config/semantic-layer")
def update_semantic_layer_config(payload: SemanticLayerConfigPayload, current_user: dict = Depends(get_current_user)):
    """Validates and updates the semantic layer configuration file, reloading it in-memory."""
    if current_user.get("role") != "admin":
        raise HTTPException(
            status_code=403,
            detail="Access denied: Only Administrators can modify configuration settings."
        )
        
    if not agent:
        raise HTTPException(status_code=500, detail="Database agent is not initialized.")
        
    try:
        import yaml
        
        # 1. Fetch valid tables and columns from the database for validation
        inspector = inspect(agent.engine)
        valid_schema = {}
        for table_name in agent.db.get_usable_table_names():
            valid_schema[table_name] = [col["name"] for col in inspector.get_columns(table_name)]
            
        # 2. Validation Checks
        # Validate entities
        for ent_name, ent_data in payload.entities.items():
            tbl_name = ent_data.get("table_name")
            if not tbl_name:
                raise HTTPException(status_code=400, detail=f"Entity '{ent_name}' is missing table_name.")
            if tbl_name not in valid_schema:
                raise HTTPException(status_code=400, detail=f"Table '{tbl_name}' mapped to entity '{ent_name}' does not exist in database.")
                
            pk = ent_data.get("primary_key")
            if pk and pk not in valid_schema[tbl_name]:
                raise HTTPException(status_code=400, detail=f"Primary key '{pk}' in entity '{ent_name}' does not exist in table '{tbl_name}'.")
                
            fields = ent_data.get("fields", {})
            for logical_f, physical_f in fields.items():
                col_name = physical_f.get("column_name") if isinstance(physical_f, dict) else physical_f
                if col_name not in valid_schema[tbl_name]:
                    raise HTTPException(status_code=400, detail=f"Field '{logical_f}' maps to non-existent column '{col_name}' in table '{tbl_name}'.")

        # Validate relationships
        for rel in payload.relationships:
            from_ent = rel.get("from_entity")
            to_ent = rel.get("to_entity")
            if from_ent not in payload.entities:
                raise HTTPException(status_code=400, detail=f"Relationship has non-existent source entity '{from_ent}'.")
            if to_ent not in payload.entities:
                raise HTTPException(status_code=400, detail=f"Relationship has non-existent destination entity '{to_ent}'.")
                
            from_tbl = payload.entities[from_ent]["table_name"]
            to_tbl = payload.entities[to_ent]["table_name"]
            
            join_keys = rel.get("join_keys", {})
            from_key = join_keys.get("from_key")
            to_key = join_keys.get("to_key")
            
            if from_key not in valid_schema[from_tbl]:
                raise HTTPException(status_code=400, detail=f"Join key '{from_key}' does not exist in table '{from_tbl}'.")
            if to_key not in valid_schema[to_tbl]:
                raise HTTPException(status_code=400, detail=f"Join key '{to_key}' does not exist in table '{to_tbl}'.")

        # 3. Write back to file
        base_dir = os.path.dirname(os.path.abspath(__file__))
        yaml_path = os.path.join(base_dir, "semantic_layer.yaml")
        
        # Convert Pydantic payload to Python dict
        config_dict = payload.model_dump()
        
        with open(yaml_path, "w", encoding="utf-8") as f:
            yaml.dump(config_dict, f, default_flow_style=False, sort_keys=False)
            
        # 4. Hot-reload agent's semantic layer, Metadata RAG, and FewShotLibrary in-memory
        from .semantic_layer import SemanticLayer
        from .metadata_rag import MetadataRAG
        from .few_shot_library import FewShotLibrary
        agent.semantic_layer = SemanticLayer(yaml_path)
        agent.metadata_rag = MetadataRAG(agent.engine, yaml_path)
        agent.few_shot_library = FewShotLibrary(yaml_path)
        
        # Clear database cache to prevent returning stale cached results
        if cache_manager:
            try:
                cache_manager.clear()
            except Exception as e:
                print(f"[Config Editor] Warning: Failed to clear cache: {e}")
        
        return {"success": True, "message": "Semantic layer configuration saved and hot-reloaded successfully."}
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class TestMetricPayload(BaseModel):
    formula: str


@app.post("/api/config/test-metric")
def test_metric_formula(payload: TestMetricPayload, current_user: dict = Depends(get_current_user)):
    """Dry-runs a metric SQL formula against the active database connection to verify syntax."""
    if current_user.get("role") != "admin":
        raise HTTPException(
            status_code=403,
            detail="Access denied: Only Administrators can test metric queries."
        )
    if not agent:
        raise HTTPException(status_code=500, detail="Database agent is not initialized.")
        
    formula = payload.formula.strip()
    if not formula:
        raise HTTPException(status_code=400, detail="Metric formula cannot be empty.")
        
    try:
        agent.audit_sql_query(formula)
    except ValueError as val_err:
        raise HTTPException(status_code=400, detail=str(val_err))
        
    try:
        from sqlalchemy import text
        with agent.engine.connect() as conn:
            try:
                # Try EXPLAIN first
                conn.execute(text(f"EXPLAIN {formula}"))
            except Exception:
                # Fallback to SELECT * FROM (<formula>) LIMIT 0
                conn.execute(text(f"SELECT * FROM ({formula}) LIMIT 0"))
        return {"success": True, "message": "Metric formula query compiled successfully."}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/config/discover")
def discover_schema_config(current_user: dict = Depends(get_current_user)):
    """Inspects the active database schema across all registered engines to auto-discover entities and joins."""
    if current_user.get("role") != "admin":
        raise HTTPException(
            status_code=403,
            detail="Access denied: Only Administrators can auto-discover database schema mappings."
        )
    if not agent:
        raise HTTPException(status_code=500, detail="Database agent is not initialized.")
        
    try:
        discovered_entities = {}
        discovered_relationships = []
        
        def clean_entity_name(tbl: str) -> str:
            name = tbl.lower()
            if name.endswith("ies"):
                name = name[:-3] + "y"
            elif name.endswith("ses"):
                name = name[:-2] + "is"  # diagnoses -> diagnosis
            elif name.endswith("es") and not name.endswith("ces"):
                name = name[:-2]
            elif name.endswith("s") and not name.endswith("ss"):
                name = name[:-1]
            return "".join(part.capitalize() for part in name.split("_"))
            
        from backend.agent import TABLE_DB_MAPPINGS
        
        # Iterate over all registered database engines
        for db_name, engine in agent.db_engines.items():
            try:
                inspector = inspect(engine)
                for table_name in inspector.get_table_names():
                    # Check if this table is expected in the current DB mapping (or default fallback)
                    # to prevent duplicate entities from fallbacks
                    expected_db = TABLE_DB_MAPPINGS.get(table_name, "db_local_ehr")
                    if expected_db != db_name:
                        continue
                        
                    ent_name = clean_entity_name(table_name)
                    
                    # Fetch columns and types
                    cols_info = inspector.get_columns(table_name)
                    
                    # Guess Primary Key
                    pk_info = inspector.get_pk_constraint(table_name)
                    pk_cols = pk_info.get("constrained_columns", [])
                    primary_key = pk_cols[0] if pk_cols else ""
                    
                    if not primary_key:
                        col_names_lower = [c["name"].lower() for c in cols_info]
                        if "id" in col_names_lower:
                            primary_key = cols_info[col_names_lower.index("id")]["name"]
                        else:
                            for col in cols_info:
                                cname = col["name"].lower()
                                if cname.endswith("_id") or cname == f"{table_name.rstrip('s').lower()}_id":
                                    primary_key = col["name"]
                                    break
                    
                    fields = {}
                    for col in cols_info:
                        cname = col["name"]
                        cname_lower = cname.lower()
                        
                        # Guess classification
                        classification = "none"
                        if "name" in cname_lower:
                            classification = "pii_name"
                        elif "dob" in cname_lower or "birth" in cname_lower:
                            classification = "pii_dob"
                        elif "phone" in cname_lower or "cell" in cname_lower or "mobile" in cname_lower:
                            classification = "pii_phone"
                        elif "email" in cname_lower or "mail" in cname_lower:
                            classification = "pii_email"
                        elif any(kw in cname_lower for kw in ["charge", "cost", "amount", "price", "fee"]):
                            classification = "financial"
                            
                        logical_f = "".join(part if idx == 0 else part.capitalize() for idx, part in enumerate(cname.split("_")))
                        
                        if classification == "none":
                            fields[logical_f] = cname
                        else:
                            fields[logical_f] = {
                                "column_name": cname,
                                "classification": classification
                            }
                            
                    discovered_entities[ent_name] = {
                        "table_name": table_name,
                        "primary_key": primary_key,
                        "description": f"Auto-discovered mappings for physical table '{table_name}'.",
                        "fields": fields
                    }
                    
                    # Discover Relationships via Foreign Keys
                    fkeys = inspector.get_foreign_keys(table_name)
                    for fk in fkeys:
                        ref_table = fk.get("referred_table")
                        constrained_cols = fk.get("constrained_columns", [])
                        referred_cols = fk.get("referred_columns", [])
                        
                        if constrained_cols and referred_cols and ref_table:
                            discovered_relationships.append({
                                "from_entity": ent_name,
                                "to_entity": clean_entity_name(ref_table),
                                "join_type": "many_to_one",
                                "join_keys": {
                                    "from_key": constrained_cols[0],
                                    "to_key": referred_cols[0]
                                }
                            })
            except Exception as engine_err:
                print(f"Skipping auto-discovery for database {db_name}: {engine_err}")
        
        return {
            "success": True,
            "entities": discovered_entities,
            "relationships": discovered_relationships
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/config/audit-logs")
def get_audit_logs(current_user: dict = Depends(get_current_user)):
    """Retrieves all immutable audit logs, restricted to administrators."""
    if current_user.get("role") != "admin":
        raise HTTPException(
            status_code=403,
            detail="Access denied: Only Administrators can view audit logs."
        )
    if not audit_ledger:
        raise HTTPException(status_code=500, detail="Audit ledger is not initialized.")
    try:
        logs = audit_ledger.get_all_logs()
        return {"success": True, "logs": logs}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/config/verify-audit-ledger")
def verify_audit_ledger_endpoint(current_user: dict = Depends(get_current_user)):
    """Verifies the integrity of the audit ledger hash chain, restricted to administrators."""
    if current_user.get("role") != "admin":
        raise HTTPException(
            status_code=403,
            detail="Access denied: Only Administrators can verify the audit ledger."
        )
    if not audit_ledger:
        raise HTTPException(status_code=500, detail="Audit ledger is not initialized.")
    try:
        verified, tampered_ids = audit_ledger.verify_ledger_integrity()
        return {
            "success": True,
            "verified": verified,
            "tampered_ids": tampered_ids,
            "message": "Audit ledger integrity verified successfully." if verified else "Audit ledger tampering detected!"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/config/git-info")
def get_git_info(current_user: dict = Depends(get_current_user)):
    """Retrieves current Git status, active branch, and list of branches, restricted to administrators."""
    if current_user.get("role") != "admin":
        raise HTTPException(
            status_code=403,
            detail="Access denied: Only Administrators can view git information."
        )
    try:
        import subprocess
        # Get active branch
        active_branch = subprocess.check_output(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            text=True
        ).strip()
        
        # Get list of branches (local & remote)
        branch_output = subprocess.check_output(
            ["git", "branch", "-a"],
            text=True
        )
        branches = []
        for line in branch_output.splitlines():
            line = line.strip()
            if not line:
                continue
            name = line.lstrip("* ").strip()
            if name.startswith("remotes/origin/"):
                name = name[len("remotes/origin/"):]
            if name == "HEAD" or "origin/HEAD" in name:
                continue
            if name not in branches:
                branches.append(name)
                
        # Check if GITHUB_TOKEN is present in env
        github_token = os.environ.get("GITHUB_TOKEN")
        has_token = bool(github_token and github_token.strip() and not github_token.startswith("ghp_your_"))
        
        return {
            "success": True,
            "active_branch": active_branch,
            "branches": branches,
            "has_token": has_token
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Git metadata retrieval failed: {str(e)}")


class GitOpsPRPayload(BaseModel):
    target_branch: str
    pr_title: str
    pr_description: str


@app.post("/api/config/gitops/pr-sync")
def gitops_pr_sync(payload: GitOpsPRPayload, current_user: dict = Depends(get_current_user)):
    """Stages, commits, pushes current semantic layer config, and creates a GitHub Pull Request."""
    if current_user.get("role") != "admin":
        raise HTTPException(
            status_code=403,
            detail="Access denied: Only Administrators can execute GitOps syncs."
        )
    
    github_token = os.environ.get("GITHUB_TOKEN")
    if not github_token or not github_token.strip() or github_token.startswith("ghp_your_"):
        raise HTTPException(
            status_code=400,
            detail="GITHUB_TOKEN is missing or not configured in backend/.env. Please define it to execute PR Sync."
        )
        
    import subprocess
    import urllib.request
    import urllib.error
    import json
    
    # 1. Parse Git remote origin URL to find owner & repo
    try:
        remote_url = subprocess.check_output(["git", "remote", "get-url", "origin"], text=True).strip()
        if remote_url.endswith(".git"):
            remote_url = remote_url[:-4]
        if "github.com" in remote_url:
            parts = remote_url.split("github.com")[-1].lstrip(":").lstrip("/").split("/")
            if len(parts) >= 2:
                owner, repo = parts[0], parts[1]
            else:
                raise Exception("Could not parse owner and repository from remote URL.")
        else:
            raise Exception("Git remote origin does not point to a GitHub repository.")
    except Exception as ge:
        raise HTTPException(status_code=500, detail=f"Failed to identify GitHub repository details: {str(ge)}")
        
    try:
        # 2. Get active branch
        active_branch = subprocess.check_output(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            text=True
        ).strip()
        
        if active_branch == payload.target_branch:
            raise HTTPException(
                status_code=400,
                detail=f"Target branch cannot be equal to the active branch ({active_branch})."
            )
            
        # 3. Check for modification changes on backend/semantic_layer.yaml
        status_output = subprocess.check_output(
            ["git", "status", "--porcelain", "backend/semantic_layer.yaml"],
            text=True
        ).strip()
        
        if status_output:
            subprocess.check_call(["git", "add", "backend/semantic_layer.yaml"])
            subprocess.check_call(["git", "commit", "-m", f"chore: update semantic layer configuration via console ({payload.pr_title})"])
            
        # 4. Push active branch to remote
        subprocess.check_call(["git", "push", "origin", active_branch])
        
        # 5. Create Pull Request via GitHub API
        api_url = f"https://api.github.com/repos/{owner}/{repo}/pulls"
        data = {
            "title": payload.pr_title,
            "body": payload.pr_description or "GitOps auto-sync of Semantic Layer from Admin dashboard.",
            "head": active_branch,
            "base": payload.target_branch
        }
        
        req = urllib.request.Request(
            api_url,
            data=json.dumps(data).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {github_token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "FastAPI-GitOps-Agent",
                "Content-Type": "application/json"
            },
            method="POST"
        )
        
        try:
            with urllib.request.urlopen(req) as response:
                res_json = json.loads(response.read().decode("utf-8"))
                return {
                    "success": True,
                    "pr_url": res_json.get("html_url"),
                    "message": "Pull Request successfully created!"
                }
        except urllib.error.HTTPError as he:
            err_body = he.read().decode("utf-8")
            try:
                err_json = json.loads(err_body)
                errors = err_json.get("errors", [])
                for err in errors:
                    msg = err.get("message", "")
                    if "A pull request already exists" in msg:
                        return {
                            "success": True,
                            "pr_url": f"https://github.com/{owner}/{repo}/pulls",
                            "message": "Latest configuration changes pushed. Pull Request already exists and was updated."
                        }
                raise HTTPException(status_code=400, detail=err_json.get("message", err_body))
            except HTTPException as h_exc:
                raise h_exc
            except Exception:
                raise HTTPException(status_code=400, detail=err_body)
    except HTTPException as he:
        raise he
    except subprocess.CalledProcessError as cpe:
        raise HTTPException(
            status_code=500,
            detail=f"Git command failed: {cpe.output if hasattr(cpe, 'output') else str(cpe)}"
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"GitOps execution error: {str(e)}")


@app.get("/api/metadata")
@limiter.limit("200/minute")
def get_metadata(request: Request, current_user: dict = Depends(get_current_user)):
    """Retrieve database metadata (tables and columns) across all connections for UI sidebar."""
    if not agent:
        raise HTTPException(status_code=500, detail="Database agent is not initialized.")
    
    try:
        from backend.agent import TABLE_DB_MAPPINGS
        metadata = {}
        # Scan each registered engine in the pool
        for db_name, engine in agent.db_engines.items():
            try:
                inspector = inspect(engine)
                for table_name in inspector.get_table_names():
                    # Check if this table is expected in this database target to prevent duplicate column listing
                    expected_db = TABLE_DB_MAPPINGS.get(table_name, "db_local_ehr")
                    if expected_db == db_name:
                        columns = [col["name"] for col in inspector.get_columns(table_name)]
                        metadata[table_name] = columns
            except Exception as engine_err:
                print(f"Skipping metadata reflection for engine {db_name}: {engine_err}")
                
        return {
            "dialect": agent.db.dialect,
            "schema": metadata,
            "success": True
        }
    except Exception as e:
        return {
            "error": str(e),
            "success": False
        }


@app.post("/api/query")
@limiter.limit("100/minute")
def run_query(request: Request, query_req: QueryRequest, current_user: dict = Depends(get_current_user)):
    """Query the agent with a natural language prompt, returning execution latency and conversational response summary."""
    if not agent:
        raise HTTPException(status_code=500, detail="Database agent is not initialized.")
        
    # Under test mode or dynamic development, reload configs on each query to keep in-sync with restored yaml backups
    if True:
        try:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            yaml_path = os.path.join(base_dir, "semantic_layer.yaml")
            from .semantic_layer import SemanticLayer
            from .metadata_rag import MetadataRAG
            from .few_shot_library import FewShotLibrary
            agent.semantic_layer = SemanticLayer(yaml_path)
            agent.metadata_rag = MetadataRAG(agent.engine, yaml_path)
            agent.ontology = agent.metadata_rag.ontology
            agent.few_shot_library = FewShotLibrary(yaml_path)
        except Exception as reload_err:
            print(f"[Testing Hot-Reload] Failed to reload configurations: {reload_err}")
    
    if not query_req.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    if len(query_req.question.strip()) > 500:
        raise HTTPException(
            status_code=400, 
            detail="Question exceeds maximum permitted length of 500 characters."
        )

    start_time = time.perf_counter()

    tenant_id = current_user.get("attributes", {}).get("tenant_id", "default")

    if model_gateway:
        quota = model_gateway.check_quota(tenant_id)
        if not quota["allowed"]:
            raise HTTPException(
                status_code=429,
                detail=f"Daily token quota exceeded for tenant '{tenant_id}' ({quota['used']}/{quota['limit']} tokens).",
            )

    # 1. Attempt to serve from Cache (skip cache for deep_research mode)
    if cache_manager and not query_req.deep_research:
        cached = cache_manager.get(query_req.question, tenant_id=tenant_id)
        if cached:
            elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
            cached_tokens = cached.get("tokens") or {}
            model = "Unknown Model"
            retries = 0
            retrieved_tables = []
            rag_savings_pct = 0.0
            retrieved_few_shots = []
            scan_breakdown = []
            optimizer_advisories = []
            raw_plan = ""
            estimated_cost = 0.0
            if isinstance(cached_tokens, dict):
                cached_tokens = cached_tokens.copy()
                model = cached_tokens.pop("model", "Unknown Model") or "Unknown Model"
                retries = cached_tokens.pop("retries", 0) or 0
                retrieved_tables = cached_tokens.pop("retrieved_tables", []) or []
                rag_savings_pct = cached_tokens.pop("rag_savings_pct", 0.0) or 0.0
                retrieved_few_shots = cached_tokens.pop("retrieved_few_shots", []) or []
                scan_breakdown = cached_tokens.pop("scan_breakdown", []) or []
                optimizer_advisories = cached_tokens.pop("optimizer_advisories", []) or []
                raw_plan = cached_tokens.pop("raw_plan", "") or ""
                estimated_cost = cached_tokens.pop("estimated_cost", 0.0) or 0.0
            
            # Apply dynamic masking on cached raw results
            raw_results = cached.get("result")
            masked_results = apply_policy_masking(raw_results, cached.get("query"), current_user, agent)
            
            # Record audit log
            if audit_ledger:
                try:
                    audit_ledger.write_audit_log(
                        username=current_user.get("username", "anonymous"),
                        role=current_user.get("role", "researcher"),
                        prompt=query_req.question,
                        sql_query=cached.get("query", ""),
                        latency_ms=elapsed_ms,
                        dataset=masked_results
                    )
                except Exception as audit_err:
                    print(f"Audit logging failed on cache hit: {audit_err}")
            
            return {
                "query": cached.get("query"),
                "result": masked_results,
                "summary": cached.get("summary", ""),
                "tokens": cached_tokens if cached_tokens else None,
                "success": True,
                "cached": True,
                "latency_ms": elapsed_ms,
                "latency_breakdown": {
                    "cache": elapsed_ms,
                    "schema": 0.0,
                    "generation": 0.0,
                    "execution": 0.0,
                    "summarization": 0.0
                },
                "model": model,
                "retries": retries,
                "is_expert_matched": False,
                "lineage": {},
                "estimated_cost": estimated_cost,
                "retrieved_tables": retrieved_tables,
                "rag_savings_pct": rag_savings_pct,
                "retrieved_few_shots": retrieved_few_shots,
                "scan_breakdown": scan_breakdown,
                "optimizer_advisories": optimizer_advisories,
                "raw_plan": raw_plan,
                "error": None
            }


    # 2. Run agent if cache miss
    try:
        effective_user = dict(current_user)
        if query_req.space_id and space_manager:
            sp = space_manager.get_space(query_req.space_id)
            if sp and sp.get("allowed_tables"):
                effective_user["space_allowed_tables"] = sp["allowed_tables"]

        res = agent.query_detailed(
            query_req.question,
            user_context=effective_user,
            thread_id=query_req.thread_id,
            skip_clarification=query_req.skip_clarification,
            deep_research=query_req.deep_research,
        )
        elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)

        if res.get("needs_clarification"):
            return {
                "query": "",
                "result": [],
                "summary": res.get("clarification_question", ""),
                "tokens": None,
                "success": True,
                "cached": False,
                "latency_ms": elapsed_ms,
                "latency_breakdown": res.get("latency_breakdown", {}),
                "model": res.get("model", "gpt-4o-mini"),
                "retries": 0,
                "is_expert_matched": False,
                "lineage": {},
                "estimated_cost": 0.0,
                "retrieved_tables": [],
                "rag_savings_pct": 0.0,
                "retrieved_few_shots": [],
                "scan_breakdown": [],
                "optimizer_advisories": [],
                "raw_plan": "",
                "needs_clarification": True,
                "clarification_question": res.get("clarification_question", ""),
                "clarification_options": res.get("clarification_options", []),
                "ontology_matches": {},
                "matched_values": [],
                "assumptions": [],
                "followups": [],
                "research_steps": [],
                "error": None,
            }

        raw_result = res["result"]
        conversational_summary = res.get("summary", "")
        
        success = True
        error_message = None
        if isinstance(raw_result, str) and raw_result.startswith("Error executing query:"):
            if "Security violation" in raw_result or "Cost violation" in raw_result:
                success = True
                parsed_data = raw_result
            else:
                success = False
                error_message = raw_result
                parsed_data = []
        else:
            try:
                parsed_data = ast.literal_eval(raw_result)
            except Exception:
                parsed_data = raw_result

        # 3. Store in Cache if successfully executed (unmasked raw data, skip deep_research)
        if success and cache_manager and not query_req.deep_research:
            cached_tokens_payload = {**(res["tokens"] or {})} if res["tokens"] else {}
            cached_tokens_payload["model"] = res.get("model", "gpt-4o-mini")
            cached_tokens_payload["retries"] = res.get("retries", 0)
            cached_tokens_payload["retrieved_tables"] = res.get("retrieved_tables", [])
            cached_tokens_payload["rag_savings_pct"] = res.get("rag_savings_pct", 0.0)
            cached_tokens_payload["retrieved_few_shots"] = res.get("retrieved_few_shots", [])
            cached_tokens_payload["scan_breakdown"] = res.get("scan_breakdown", [])
            cached_tokens_payload["optimizer_advisories"] = res.get("optimizer_advisories", [])
            cached_tokens_payload["raw_plan"] = res.get("raw_plan", "")
            cached_tokens_payload["estimated_cost"] = res.get("estimated_cost", 0.0)
            
            cache_manager.set(
                question=query_req.question,
                query=res["query"],
                result=parsed_data,
                summary=conversational_summary,
                tokens=cached_tokens_payload,
                tenant_id=tenant_id
            )

        # Apply dynamic masking on raw parsed data before returning to this specific user
        masked_parsed_data = apply_policy_masking(parsed_data, res["query"], current_user, agent)

        # Record audit log
        if audit_ledger:
            try:
                audit_ledger.write_audit_log(
                    username=current_user.get("username", "anonymous"),
                    role=current_user.get("role", "researcher"),
                    prompt=query_req.question,
                    sql_query=res["query"],
                    latency_ms=elapsed_ms,
                    dataset=masked_parsed_data
                )
            except Exception as audit_err:
                print(f"Audit logging failed: {audit_err}")

        return {
            "query": res["query"],
            "result": masked_parsed_data,
            "summary": conversational_summary,
            "tokens": res["tokens"],
            "success": success,
            "cached": False,
            "latency_ms": elapsed_ms,
            "latency_breakdown": res.get("latency_breakdown", {}),
            "model": res.get("model", "gpt-4o-mini"),
            "retries": res.get("retries", 0),
            "is_expert_matched": res.get("is_expert_matched", False),
            "lineage": res.get("lineage", {}),
            "estimated_cost": res.get("estimated_cost", 0.0),
            "retrieved_tables": res.get("retrieved_tables", []),
            "rag_savings_pct": res.get("rag_savings_pct", 0.0),
            "retrieved_few_shots": res.get("retrieved_few_shots", []),
            "scan_breakdown": res.get("scan_breakdown", []),
            "optimizer_advisories": res.get("optimizer_advisories", []),
            "raw_plan": res.get("raw_plan", ""),
            "needs_clarification": False,
            "clarification_question": "",
            "clarification_options": [],
            "ontology_matches": res.get("ontology_matches", {}),
            "matched_values": res.get("matched_values", []),
            "assumptions": res.get("assumptions", []),
            "followups": res.get("followups", []),
            "research_steps": res.get("research_steps", []),
            "error": error_message
        }
    except Exception as e:

        elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
        return {
            "error": str(e),
            "success": False,
            "latency_ms": elapsed_ms,
            "latency_breakdown": {
                "cache": 0.0,
                "schema": 0.0,
                "generation": 0.0,
                "execution": 0.0,
                "summarization": 0.0
            },
            "model": "Unknown Model",
            "retries": 0,
            "is_expert_matched": False,
            "lineage": {},
            "estimated_cost": 0.0,
            "retrieved_tables": [],
            "rag_savings_pct": 0.0,
            "retrieved_few_shots": []
        }


@app.get("/api/history/{thread_id}")
def get_thread_history(thread_id: str, current_user: dict = Depends(get_current_user)):
    """Retrieves and parses the conversational message history for a given session thread ID."""
    if not agent:
        raise HTTPException(status_code=500, detail="Database agent is not initialized.")
    try:
        from langchain_core.messages import AIMessage, HumanMessage
        
        config = {"configurable": {"thread_id": thread_id}}
        state = agent.agent.get_state(config)
        messages = state.values.get("messages", [])
        
        # Group messages into sequential conversation turns
        turns = []
        current_turn = None
        
        for msg in messages:
            if isinstance(msg, HumanMessage):
                if current_turn:
                    turns.append(current_turn)
                current_turn = {
                    "question": msg.content,
                    "ai_messages": []
                }
            elif isinstance(msg, AIMessage) and current_turn is not None:
                current_turn["ai_messages"].append(msg.content)
                
        if current_turn:
            turns.append(current_turn)
            
        resolved_turns = []
        for turn in turns:
            question = turn["question"]
            ai_msgs = turn["ai_messages"]
            
            sql = ""
            result = ""
            summary = ""
            
            non_sql_non_schema = []
            for content in ai_msgs:
                if "SELECT" in content.upper() and not sql:
                    sql = content
                elif "CREATE TABLE" in content:
                    pass
                else:
                    non_sql_non_schema.append(content)
                    
            if len(non_sql_non_schema) == 1:
                summary = non_sql_non_schema[0]
            elif len(non_sql_non_schema) >= 2:
                summary = non_sql_non_schema[-1]
                result = non_sql_non_schema[0]
                
            # Apply dynamic masking on historical raw results if applicable
            masked_result = result
            if result and sql:
                try:
                    # Apply ABAC/PII policy masking just like E2E run
                    parsed_result = ast.literal_eval(result)
                    masked_parsed = apply_policy_masking(parsed_result, sql, current_user, agent)
                    masked_result = masked_parsed
                except Exception:
                    try:
                        import json
                        parsed_result = json.loads(result)
                        masked_parsed = apply_policy_masking(parsed_result, sql, current_user, agent)
                        masked_result = masked_parsed
                    except Exception:
                        pass
                
            resolved_turns.append({
                "question": question,
                "query": sql,
                "result": masked_result,
                "summary": summary
            })
            
        return {"success": True, "history": resolved_turns}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/feedback")
def submit_feedback(feedback_req: FeedbackRequest, current_user: dict = Depends(get_current_user)):
    """Logs user feedback (ratings and comments) for clinical queries into a SQLite database."""
    try:
        import sqlite3
        db_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache.db")
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS query_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                thread_id TEXT NOT NULL,
                username TEXT NOT NULL,
                question TEXT NOT NULL,
                sql_query TEXT NOT NULL,
                rating INTEGER NOT NULL,
                comment TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()
        
        cursor.execute("""
            INSERT INTO query_feedback (thread_id, username, question, sql_query, rating, comment)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            feedback_req.thread_id,
            current_user.get("username", "anonymous"),
            feedback_req.question,
            feedback_req.sql_query,
            feedback_req.rating,
            feedback_req.comment
        ))
        conn.commit()
        conn.close()
        
        return {"success": True, "message": "Feedback submitted successfully."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/config/ontology")
def get_ontology_config(current_user: dict = Depends(get_current_user)):
    """Returns the active domain ontology (concepts, synonyms, value mappings, axioms) and value-index stats."""
    if not agent:
        raise HTTPException(status_code=500, detail="Database agent is not initialized.")
    try:
        summary = agent.ontology.get_ontology_summary()
        summary["value_index_stats"] = agent.metadata_rag.get_value_index_stats()
        return summary
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class OntologyUpdatePayload(BaseModel):
    concepts: dict = {}
    synonyms: dict = {}
    value_mappings: dict = {}
    axioms: dict = {}


@app.post("/api/config/ontology")
def update_ontology_config(payload: OntologyUpdatePayload, current_user: dict = Depends(get_current_user)):
    """Updates the ontology section of semantic_layer.yaml and hot-reloads OntologyLayer & MetadataRAG."""
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Only Administrators can modify ontology.")
    if not agent:
        raise HTTPException(status_code=500, detail="Database agent is not initialized.")
    try:
        import yaml
        from .ontology import OntologyLayer
        from .metadata_rag import MetadataRAG

        base_dir = os.path.dirname(os.path.abspath(__file__))
        yaml_path = os.path.join(base_dir, "semantic_layer.yaml")
        with open(yaml_path, "r", encoding="utf-8") as f:
            config_data = yaml.safe_load(f) or {}

        config_data["ontology"] = {
            "concepts": payload.concepts,
            "synonyms": payload.synonyms,
            "value_mappings": payload.value_mappings,
            "axioms": payload.axioms,
        }
        with open(yaml_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(config_data, f, sort_keys=False, allow_unicode=True)

        agent.metadata_rag = MetadataRAG(agent.engine, yaml_path)
        agent.ontology = agent.metadata_rag.ontology
        return {"success": True, "message": "Ontology updated and hot-reloaded.", "stats": agent.ontology.get_ontology_summary()["stats"]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/config/benchmarks")
def get_genie_benchmarks(current_user: dict = Depends(get_current_user)):
    """Returns curated Genie NL2SQL & Ontology benchmark cases."""
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Only Administrators can view benchmarks.")
    if not agent:
        raise HTTPException(status_code=500, detail="Database agent is not initialized.")
    from .benchmarks import GenieBenchmarkRunner
    runner = GenieBenchmarkRunner(agent)
    return {"benchmarks": runner.get_benchmarks(), "history": runner.get_history()}


class BenchmarkRunRequest(BaseModel):
    run_live_llm: bool = False


@app.post("/api/config/benchmarks/run")
def run_genie_benchmarks(req: BenchmarkRunRequest = BenchmarkRunRequest(), current_user: dict = Depends(get_current_user)):
    """Executes Genie benchmarks against Ontology, MetadataRAG, and SQL engine."""
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Only Administrators can run benchmarks.")
    if not agent:
        raise HTTPException(status_code=500, detail="Database agent is not initialized.")
    try:
        from .benchmarks import GenieBenchmarkRunner
        runner = GenieBenchmarkRunner(agent)
        res = runner.run_benchmarks(run_live_llm=req.run_live_llm)
        res["history"] = runner.get_history()
        return res
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/config/audit-daemon/status")
def get_audit_daemon_status(current_user: dict = Depends(get_current_user)):
    """Returns status and recent tamper alerts from the Audit Verification Daemon."""
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Admin only.")
    if not audit_daemon:
        raise HTTPException(status_code=500, detail="Audit daemon not initialized.")
    return audit_daemon.get_status()


@app.post("/api/config/audit-daemon/scan")
def run_audit_daemon_scan(current_user: dict = Depends(get_current_user)):
    """Triggers an immediate cryptographic hash-chain verification scan."""
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Admin only.")
    if not audit_daemon:
        raise HTTPException(status_code=500, detail="Audit daemon not initialized.")
    return audit_daemon.scan_once()


class KPIMonitorPayload(BaseModel):
    name: str
    question: str
    sql_query: str
    threshold_op: str = ">"
    threshold_value: float = 0.0
    schedule_cron: str = "0 8 * * *"


@app.get("/api/config/kpi-monitors")
def list_kpi_monitors(current_user: dict = Depends(get_current_user)):
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Admin only.")
    if not kpi_service:
        raise HTTPException(status_code=500, detail="KPI monitor service not initialized.")
    return {"monitors": kpi_service.list_monitors()}


@app.post("/api/config/kpi-monitors")
def create_kpi_monitor(payload: KPIMonitorPayload, current_user: dict = Depends(get_current_user)):
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Admin only.")
    if not kpi_service:
        raise HTTPException(status_code=500, detail="KPI monitor service not initialized.")
    if agent:
        agent.audit_sql_query(payload.sql_query)
    return kpi_service.create_monitor(
        name=payload.name,
        question=payload.question,
        sql_query=payload.sql_query,
        threshold_op=payload.threshold_op,
        threshold_value=payload.threshold_value,
        schedule_cron=payload.schedule_cron,
    )


@app.post("/api/config/kpi-monitors/run")
def run_kpi_monitors(current_user: dict = Depends(get_current_user)):
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Admin only.")
    if not kpi_service or not agent:
        raise HTTPException(status_code=500, detail="KPI monitor service or agent not initialized.")
    return {"evaluations": kpi_service.evaluate_all(agent.engine)}


@app.delete("/api/config/kpi-monitors/{monitor_id}")
def delete_kpi_monitor(monitor_id: int, current_user: dict = Depends(get_current_user)):
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Admin only.")
    if not kpi_service:
        raise HTTPException(status_code=500, detail="KPI monitor service not initialized.")
    return {"deleted": kpi_service.delete_monitor(monitor_id)}


@app.post("/api/query/stream")
def stream_query(query_req: QueryRequest, current_user: dict = Depends(get_current_user)):
    """Streams real-time NL2SQL agent stages via Server-Sent Events (SSE)."""
    if not agent:
        raise HTTPException(status_code=500, detail="Database agent is not initialized.")
    if not query_req.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    import json

    def event_generator():
        t0 = time.perf_counter()
        yield f"event: stage\ndata: {json.dumps({'stage': 'ontology_rag', 'message': 'Resolving ontology concepts & schema...'})}\n\n"
        onto = agent.ontology.resolve_concepts(query_req.question)
        yield f"event: stage\ndata: {json.dumps({'stage': 'sql_generation', 'message': 'Generating, auditing & executing SQL...', 'resolved_tables': onto.get('resolved_tables', [])})}\n\n"
        res = agent.query_detailed(
            query_req.question,
            user_context=current_user,
            thread_id=query_req.thread_id,
            skip_clarification=query_req.skip_clarification,
            deep_research=query_req.deep_research,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)

        if res.get("needs_clarification"):
            payload = {
                "stage": "complete",
                "success": True,
                "cached": False,
                "latency_ms": elapsed_ms,
                "needs_clarification": True,
                "clarification_question": res.get("clarification_question", ""),
                "clarification_options": res.get("clarification_options", []),
                "query": "",
                "result": [],
                "summary": res.get("clarification_question", ""),
            }
            yield f"event: complete\ndata: {json.dumps(payload, default=str)}\n\n"
            return

        raw_result = res.get("result", "")
        success = True
        error_message = None
        if isinstance(raw_result, str) and raw_result.startswith("Error executing query:"):
            if "Security violation" in raw_result or "Cost violation" in raw_result:
                parsed_data = raw_result
            else:
                success = False
                error_message = raw_result
                parsed_data = []
        else:
            try:
                parsed_data = ast.literal_eval(raw_result)
            except Exception:
                parsed_data = raw_result

        masked_data = apply_policy_masking(parsed_data, res.get("query", ""), current_user, agent)

        if audit_ledger:
            try:
                audit_ledger.write_audit_log(
                    username=current_user.get("username", "anonymous"),
                    role=current_user.get("role", "researcher"),
                    prompt=query_req.question,
                    sql_query=res.get("query", ""),
                    latency_ms=elapsed_ms,
                    dataset=masked_data,
                )
            except Exception:
                pass

        payload = {
            "stage": "complete",
            "success": success,
            "cached": False,
            "latency_ms": elapsed_ms,
            "query": res.get("query", ""),
            "result": masked_data,
            "summary": res.get("summary", ""),
            "tokens": res.get("tokens"),
            "latency_breakdown": res.get("latency_breakdown", {}),
            "model": res.get("model", "gpt-4o-mini"),
            "retries": res.get("retries", 0),
            "is_expert_matched": res.get("is_expert_matched", False),
            "lineage": res.get("lineage", {}),
            "estimated_cost": res.get("estimated_cost", 0.0),
            "retrieved_tables": res.get("retrieved_tables", []),
            "rag_savings_pct": res.get("rag_savings_pct", 0.0),
            "retrieved_few_shots": res.get("retrieved_few_shots", []),
            "scan_breakdown": res.get("scan_breakdown", []),
            "optimizer_advisories": res.get("optimizer_advisories", []),
            "raw_plan": res.get("raw_plan", ""),
            "needs_clarification": False,
            "ontology_matches": res.get("ontology_matches", {}),
            "matched_values": res.get("matched_values", []),
            "assumptions": res.get("assumptions", []),
            "followups": res.get("followups", []),
            "research_steps": res.get("research_steps", []),
            "error": error_message,
        }
        yield f"event: complete\ndata: {json.dumps(payload, default=str)}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


class CandidateApprovalPayload(BaseModel):
    candidate_type: str  # 'metric' | 'few_shot' | 'synonym'
    payload: dict


@app.get("/api/config/discover-intelligence")
def discover_semantic_intelligence(current_user: dict = Depends(get_current_user)):
    """Mines audit logs and positive feedback for candidate Metrics, Few-Shots, and Synonyms."""
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Admin only.")
    if not agent:
        raise HTTPException(status_code=500, detail="Database agent is not initialized.")
    try:
        from .semantic_discovery import SemanticDiscoveryEngine
        engine = SemanticDiscoveryEngine(yaml_path=agent.semantic_layer.config_path)
        res = engine.discover()
        res["vector_library_stats"] = agent.few_shot_library.get_stats()
        return res
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/config/approve-candidate")
def approve_semantic_candidate(req: CandidateApprovalPayload, current_user: dict = Depends(get_current_user)):
    """Promotes a discovered candidate metric, few-shot, or synonym into semantic_layer.yaml and hot-reloads."""
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Admin only.")
    if not agent:
        raise HTTPException(status_code=500, detail="Database agent is not initialized.")
    try:
        from .semantic_discovery import SemanticDiscoveryEngine
        from .semantic_layer import SemanticLayer
        from .metadata_rag import MetadataRAG
        from .few_shot_library import FewShotLibrary

        yaml_path = agent.semantic_layer.config_path
        engine = SemanticDiscoveryEngine(yaml_path=yaml_path)
        res = engine.promote_candidate(req.candidate_type, req.payload)

        agent.semantic_layer = SemanticLayer(yaml_path)
        agent.metadata_rag = MetadataRAG(agent.engine, yaml_path)
        agent.ontology = agent.metadata_rag.ontology
        agent.few_shot_library = FewShotLibrary(yaml_path)
        if cache_manager:
            cache_manager.clear()

        res["vector_library_stats"] = agent.few_shot_library.get_stats()
        return res
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/auth/sso-config")
def get_sso_config():
    """Returns enterprise OIDC/SSO configuration status."""
    from .auth import get_sso_status
    return get_sso_status()


@app.get("/api/health")
def health_liveness():
    """Kubernetes/Docker liveness probe."""
    return {"status": "ok", "version": APP_VERSION}


@app.get("/api/version")
def get_platform_version():
    """Returns canonical platform version and enabled enterprise v1.0.0 capabilities."""
    return {
        "version": APP_VERSION,
        "release": f"v{APP_VERSION}",
        "capabilities": [
            "ontology_layer",
            "genie_spaces",
            "sql_abac_pushdown",
            "oidc_sso",
            "federated_duckdb",
            "mosaic_ai_gateway",
            "hybrid_rag_rrf",
            "lakehouse_monitoring",
            "visual_dashboards_ws",
            "k8s_helm_terraform",
        ],
    }


@app.get("/api/ready")
def health_readiness():
    """Kubernetes/Docker readiness probe verifying DB pool, cache, and audit ledger."""
    db_ok = False
    if agent and agent.engine:
        try:
            from sqlalchemy import text
            with agent.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False

    audit_ok = True
    if audit_ledger:
        try:
            audit_ok, _ = audit_ledger.verify_ledger_integrity()
        except Exception:
            audit_ok = False

    ready = db_ok and audit_ok
    if not ready:
        raise HTTPException(status_code=503, detail={"status": "degraded", "db_ok": db_ok, "audit_ok": audit_ok})
    return {"status": "ready", "db_ok": db_ok, "cache_ok": cache_manager is not None, "audit_ok": audit_ok}


@app.get("/api/config/scheduler-status")
def get_scheduler_status(current_user: dict = Depends(get_current_user)):
    """Returns background scheduler status for AuditVerificationDaemon, KPIMonitorService, and VectorStore."""
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Admin only.")
    return {
        "audit_daemon": audit_daemon.get_status() if audit_daemon else {},
        "kpi_scheduler": kpi_service.get_scheduler_status() if kpi_service else {},
        "vector_store": agent.few_shot_library.vector_store.get_backend_info() if agent else {},
    }


@app.get("/api/config/lineage-graph")
def get_catalog_lineage_graph(current_user: dict = Depends(get_current_user)):
    """Builds Unity Catalog-style Table -> Column (Sensitivity Tags) -> Metric -> KPI Monitor lineage graph."""
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Admin only.")
    if not agent:
        raise HTTPException(status_code=500, detail="Database agent is not initialized.")

    entities = agent.semantic_layer.entities or {}
    metrics = agent.semantic_layer.metrics or {}
    monitors = kpi_service.list_monitors() if kpi_service else []

    nodes = []
    edges = []

    for ent_name, ent_val in entities.items():
        tbl = ent_val.get("table_name", "")
        ent_tags = ent_val.get("tags", [])
        tagged_cols = []
        for logical, phys in (ent_val.get("fields", {}) or {}).items():
            if isinstance(phys, dict) and phys.get("classification"):
                tagged_cols.append({"column": phys.get("column_name"), "classification": phys.get("classification")})
        nodes.append({
            "id": f"table:{tbl}",
            "type": "table",
            "label": f"{ent_name} ({tbl})",
            "tags": ent_tags,
            "sensitive_columns": tagged_cols,
        })

    for m_name, m_val in metrics.items():
        formula = str(m_val.get("formula", "")).lower()
        nodes.append({"id": f"metric:{m_name}", "type": "metric", "label": m_name})
        for ent_val in entities.values():
            tbl = ent_val.get("table_name", "").lower()
            if tbl and tbl in formula:
                edges.append({"from": f"table:{tbl}", "to": f"metric:{m_name}", "relation": "computes"})

    for mon in monitors:
        mon_id = f"kpi:{mon['id']}"
        nodes.append({"id": mon_id, "type": "kpi_monitor", "label": mon["name"]})
        sql_l = str(mon.get("sql_query", "")).lower()
        for ent_val in entities.values():
            tbl = ent_val.get("table_name", "").lower()
            if tbl and tbl in sql_l:
                edges.append({"from": f"table:{tbl}", "to": mon_id, "relation": "monitors"})

    return {
        "nodes": nodes,
        "edges": edges,
        "stats": {
            "tables": sum(1 for n in nodes if n["type"] == "table"),
            "metrics": sum(1 for n in nodes if n["type"] == "metric"),
            "kpi_monitors": sum(1 for n in nodes if n["type"] == "kpi_monitor"),
            "edges": len(edges),
        },
    }


# ===== Genie Spaces & Lakeview Dashboards Endpoints =====

class GenieSpacePayload(BaseModel):
    id: str
    name: str
    description: str = ""
    allowed_tables: list[str] = []
    instructions: str = ""


@app.get("/api/spaces")
def list_genie_spaces(current_user: dict = Depends(get_current_user)):
    if not space_manager:
        raise HTTPException(status_code=500, detail="Space manager not initialized.")
    return {"spaces": space_manager.list_spaces()}


@app.post("/api/spaces")
def create_genie_space(payload: GenieSpacePayload, current_user: dict = Depends(get_current_user)):
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Admin only.")
    if not space_manager:
        raise HTTPException(status_code=500, detail="Space manager not initialized.")
    return space_manager.create_space(
        space_id=payload.id,
        name=payload.name,
        description=payload.description,
        allowed_tables=payload.allowed_tables,
        instructions=payload.instructions,
    )


@app.delete("/api/spaces/{space_id}")
def delete_genie_space(space_id: str, current_user: dict = Depends(get_current_user)):
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Admin only.")
    if not space_manager:
        raise HTTPException(status_code=500, detail="Space manager not initialized.")
    return {"deleted": space_manager.delete_space(space_id)}


class DashboardCreatePayload(BaseModel):
    name: str
    description: str = ""


class DashboardWidgetPayload(BaseModel):
    title: str
    sql_query: str
    question: str = ""
    widget_type: str = "table"
    last_result: list | dict | str = []


@app.get("/api/dashboards")
def list_dashboards(current_user: dict = Depends(get_current_user)):
    if not dashboard_manager:
        raise HTTPException(status_code=500, detail="Dashboard manager not initialized.")
    return {"dashboards": dashboard_manager.list_dashboards()}


@app.post("/api/dashboards")
def create_dashboard(payload: DashboardCreatePayload, current_user: dict = Depends(get_current_user)):
    if not dashboard_manager:
        raise HTTPException(status_code=500, detail="Dashboard manager not initialized.")
    return dashboard_manager.create_dashboard(name=payload.name, description=payload.description)


@app.post("/api/dashboards/{dashboard_id}/widgets")
async def add_dashboard_widget(dashboard_id: int, payload: DashboardWidgetPayload, current_user: dict = Depends(get_current_user)):
    if not dashboard_manager:
        raise HTTPException(status_code=500, detail="Dashboard manager not initialized.")
    if agent and payload.sql_query:
        agent.audit_sql_query(payload.sql_query)
    widget = dashboard_manager.add_widget(
        dashboard_id=dashboard_id,
        title=payload.title,
        sql_query=payload.sql_query,
        question=payload.question,
        widget_type=payload.widget_type,
        last_result=payload.last_result,
    )
    if ws_hub:
        await ws_hub.broadcast(dashboard_id, {"event": "widget_added", "dashboard_id": dashboard_id, "widget": widget})
    return widget


@app.post("/api/dashboards/{dashboard_id}/refresh")
async def refresh_dashboard(dashboard_id: int, current_user: dict = Depends(get_current_user)):
    if not dashboard_manager or not agent:
        raise HTTPException(status_code=500, detail="Dashboard manager or agent not initialized.")
    res = dashboard_manager.refresh_dashboard(dashboard_id, agent.engine)
    if ws_hub:
        await ws_hub.broadcast(dashboard_id, {"event": "dashboard_refreshed", "dashboard_id": dashboard_id})
    return res


@app.delete("/api/dashboards/{dashboard_id}/widgets/{widget_id}")
async def delete_dashboard_widget(dashboard_id: int, widget_id: int, current_user: dict = Depends(get_current_user)):
    if not dashboard_manager:
        raise HTTPException(status_code=500, detail="Dashboard manager not initialized.")
    deleted = dashboard_manager.delete_widget(dashboard_id, widget_id)
    if deleted and ws_hub:
        await ws_hub.broadcast(dashboard_id, {"event": "widget_removed", "dashboard_id": dashboard_id, "widget_id": widget_id})
    return {"deleted": deleted}


class DashboardVisibilityPayload(BaseModel):
    visibility: str


@app.patch("/api/dashboards/{dashboard_id}/visibility")
async def update_dashboard_visibility(dashboard_id: int, payload: DashboardVisibilityPayload, current_user: dict = Depends(get_current_user)):
    if not dashboard_manager:
        raise HTTPException(status_code=500, detail="Dashboard manager not initialized.")
    try:
        res = dashboard_manager.set_visibility(dashboard_id, payload.visibility)
        if ws_hub:
            await ws_hub.broadcast(dashboard_id, {"event": "visibility_changed", **res})
        return res
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@app.websocket("/ws/dashboards/{dashboard_id}")
async def dashboard_websocket(websocket: WebSocket, dashboard_id: int):
    if not ws_hub:
        await websocket.close(code=1011)
        return
    await ws_hub.connect(dashboard_id, websocket)
    try:
        await websocket.send_json({"event": "connected", "dashboard_id": dashboard_id, "viewers": ws_hub.get_active_viewers(dashboard_id)})
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_json({"event": "pong", "dashboard_id": dashboard_id})
    except WebSocketDisconnect:
        ws_hub.disconnect(dashboard_id, websocket)


# ===== Phase 3: Multi-Cloud Connectors, Federated Compute & Async Worker Jobs =====

class ConnectorRegisterPayload(BaseModel):
    name: str
    conn_type: str
    uri: str
    metadata: dict = {}


@app.get("/api/config/connectors")
def list_connectors(current_user: dict = Depends(get_current_user)):
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Admin only.")
    if not connector_registry:
        raise HTTPException(status_code=500, detail="Connector registry not initialized.")
    return {
        "connectors": connector_registry.list_connectors(),
        "supported_types": connector_registry.get_supported_types(),
        "federated_compute_engine": federated_compute.engine_name if federated_compute else "unknown",
    }


@app.post("/api/config/connectors")
def register_connector(payload: ConnectorRegisterPayload, current_user: dict = Depends(get_current_user)):
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Admin only.")
    if not connector_registry:
        raise HTTPException(status_code=500, detail="Connector registry not initialized.")
    try:
        return connector_registry.register(payload.name, payload.conn_type, payload.uri, payload.metadata)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@app.post("/api/jobs/deep-analysis")
def submit_deep_analysis_job(query_req: QueryRequest, current_user: dict = Depends(get_current_user)):
    if not task_queue or not agent:
        raise HTTPException(status_code=500, detail="Task queue or agent not initialized.")
    job = task_queue.submit(
        "deep_analysis",
        agent.run_deep_research,
        query_req.question,
        user_context=current_user,
        thread_id=query_req.thread_id,
    )
    return {"job_id": job["job_id"], "status": job["status"]}


@app.get("/api/jobs/{job_id}")
def get_job_status(job_id: str, current_user: dict = Depends(get_current_user)):
    if not task_queue:
        raise HTTPException(status_code=500, detail="Task queue not initialized.")
    job = task_queue.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


@app.get("/api/config/ai-gateway")
def get_ai_gateway_telemetry(current_user: dict = Depends(get_current_user)):
    """Returns Mosaic AI-style multi-provider gateway status, failover events, and per-tenant token/cost telemetry."""
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Admin only.")
    if not model_gateway:
        raise HTTPException(status_code=500, detail="Model gateway not initialized.")
    return model_gateway.get_telemetry()


@app.get("/api/config/schema-drift")
def check_schema_drift(current_user: dict = Depends(get_current_user)):
    """Detects schema drift between live DB tables/columns and semantic_layer.yaml."""
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Admin only.")
    if not agent:
        raise HTTPException(status_code=500, detail="Database agent not initialized.")
    from .lakehouse_monitor import LakehouseMonitor
    return LakehouseMonitor(agent.engine, agent.semantic_layer).detect_schema_drift()


@app.get("/api/config/data-quality")
def check_data_quality(current_user: dict = Depends(get_current_user)):
    """Profiles row counts and NULL-rate quality alerts across semantic layer tables."""
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied: Admin only.")
    if not agent:
        raise HTTPException(status_code=500, detail="Database agent not initialized.")
    from .lakehouse_monitor import LakehouseMonitor
    return LakehouseMonitor(agent.engine, agent.semantic_layer).check_data_quality()
