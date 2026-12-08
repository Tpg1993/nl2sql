import sqlglot
from sqlglot import exp
from typing import Dict, Any, List, Tuple, Optional


class SQLGovernanceRewriter:
    """Unity Catalog-style pre-execution SQL AST rewriter for Row-Level ABAC pushdown
    and Column-Level governance enforcement.
    """

    @staticmethod
    def _entity_has_column(semantic_layer: Any, entity_name: str, col_name: str) -> bool:
        ent = (semantic_layer.entities or {}).get(entity_name, {})
        fields = ent.get("fields", {})
        for logical, physical in fields.items():
            phys_col = physical.get("column_name") if isinstance(physical, dict) else physical
            if phys_col and phys_col.lower() == col_name.lower():
                return True
        return False

    @classmethod
    def rewrite_for_abac(
        cls,
        sql_query: str,
        user_context: Optional[Dict[str, Any]],
        semantic_layer: Any,
        dialect: str = "sqlite",
    ) -> Tuple[str, List[str]]:
        """Injects row-level ABAC WHERE predicates into the SQL AST before execution.

        Returns (rewritten_sql, applied_policy_descriptions).
        """
        if not sql_query or not user_context or not semantic_layer:
            return sql_query, []

        role = user_context.get("role", "researcher")
        policies = semantic_layer.get_security_policies() or {}
        role_policy = policies.get("roles", {}).get(role, {})
        if role_policy.get("clearance") == "unrestricted":
            return sql_query, []

        abac_policies = role_policy.get("abac_policies", [])
        if not abac_policies:
            return sql_query, []

        try:
            parsed = sqlglot.parse_one(sql_query, read=dialect)
        except Exception:
            return sql_query, []

        if not isinstance(parsed, exp.Select):
            return sql_query, []

        # Map physical table names (lowercase) -> table alias or table name in this SELECT
        table_aliases: Dict[str, str] = {}
        for tbl in parsed.find_all(exp.Table):
            t_name = (tbl.name or "").lower()
            if t_name:
                alias = tbl.alias_or_name or tbl.name
                table_aliases[t_name] = alias

        user_attrs = user_context.get("attributes", {}) or {}
        existing_where_sql = ""
        where_node = parsed.args.get("where")
        if where_node:
            existing_where_sql = where_node.sql(dialect=dialect).lower()

        applied: List[str] = []
        for policy in abac_policies:
            ent_ctx = policy.get("entity_context")
            tbl_name = semantic_layer.get_table_name(ent_ctx)
            if not tbl_name or tbl_name.lower() not in table_aliases:
                continue

            pairs = []
            if isinstance(policy.get("attribute_matches"), list):
                pairs = policy["attribute_matches"]
            elif "attribute_match" in policy:
                pairs = [policy["attribute_match"]]

            alias = table_aliases[tbl_name.lower()]
            for pair in pairs:
                u_attr = pair.get("user_attribute")
                d_col = pair.get("db_column")
                if not u_attr or not d_col or u_attr not in user_attrs:
                    continue
                if not cls._entity_has_column(semantic_layer, ent_ctx, d_col):
                    continue

                u_val = user_attrs[u_attr]
                if d_col.lower() in existing_where_sql:
                    continue

                if isinstance(u_val, (int, float)):
                    cond_expr = sqlglot.parse_one(f"{alias}.{d_col} = {u_val}", read=dialect)
                else:
                    safe_val = str(u_val).replace("'", "''")
                    cond_expr = sqlglot.parse_one(f"{alias}.{d_col} = '{safe_val}'", read=dialect)

                parsed = parsed.where(cond_expr)
                applied.append(f"Row-level ABAC pushdown: {alias}.{d_col} = {u_val} ({ent_ctx})")

        if not applied:
            return sql_query, []

        return parsed.sql(dialect=dialect), applied
