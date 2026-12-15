import os
import time
from typing import Dict, Any, List, Optional


DEFAULT_PROVIDER_CHAIN = ["sarvam", "openai", "gemini", "anthropic", "ollama", "mock"]


class ModelGateway:
    """Mosaic AI-style Multi-Provider Model Gateway with failover routing and per-tenant cost telemetry."""

    COST_PER_1K_TOKENS = {
        "sarvam": 0.0005,
        "openai": 0.0015,
        "gemini": 0.0008,
        "anthropic": 0.0030,
        "ollama": 0.0,
        "mock": 0.0,
    }

    def __init__(self, provider_chain: Optional[List[str]] = None) -> None:
        self.provider_chain = provider_chain or DEFAULT_PROVIDER_CHAIN
        self.usage_by_tenant: Dict[str, Dict[str, Any]] = {}
        self.failover_events: List[Dict[str, Any]] = []

    def get_available_providers(self) -> List[Dict[str, Any]]:
        statuses = []
        key_map = {
            "sarvam": "SARVAM_API_KEY",
            "openai": "OPENAI_API_KEY",
            "gemini": "GEMINI_API_KEY",
            "anthropic": "ANTHROPIC_API_KEY",
            "ollama": "OLLAMA_BASE_URL",
            "mock": None,
        }
        for p in self.provider_chain:
            env_k = key_map.get(p)
            configured = True if env_k is None else bool(os.environ.get(env_k))
            statuses.append({
                "provider": p,
                "configured": configured,
                "cost_per_1k_tokens_usd": self.COST_PER_1K_TOKENS.get(p, 0.001),
            })
        return statuses

    def invoke_with_failover(self, prompt: str, handlers: Dict[str, Any]) -> Dict[str, Any]:
        """Executes prompt across configured providers with automatic failover."""
        last_error = None
        for idx, provider in enumerate(self.provider_chain):
            fn = handlers.get(provider)
            if not fn:
                continue
            t0 = time.perf_counter()
            try:
                output = fn(prompt)
                latency_ms = round((time.perf_counter() - t0) * 1000, 2)
                return {
                    "provider": provider,
                    "output": output,
                    "latency_ms": latency_ms,
                    "failovers": idx,
                }
            except Exception as e:
                last_error = str(e)
                self.failover_events.append({
                    "failed_provider": provider,
                    "error": last_error,
                    "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                })
        raise RuntimeError(f"All providers in gateway chain failed. Last error: {last_error}")

    def record_usage(self, tenant_id: str, provider: str, total_tokens: int) -> None:
        t_id = tenant_id or "default"
        rec = self.usage_by_tenant.setdefault(
            t_id,
            {"requests": 0, "total_tokens": 0, "estimated_cost_usd": 0.0, "providers": {}},
        )
        rec["requests"] += 1
        rec["total_tokens"] += int(total_tokens)
        rate = self.COST_PER_1K_TOKENS.get(provider, 0.001)
        rec["estimated_cost_usd"] = round(rec["estimated_cost_usd"] + (total_tokens / 1000.0) * rate, 6)
        rec["providers"][provider] = rec["providers"].get(provider, 0) + 1

    def check_quota(self, tenant_id: str, daily_limit: Optional[int] = None) -> Dict[str, Any]:
        """Checks whether a tenant is within its daily token quota (0 = unlimited)."""
        limit = daily_limit if daily_limit is not None else int(os.environ.get("TENANT_DAILY_TOKEN_QUOTA", "0"))
        t_id = tenant_id or "default"
        used = self.usage_by_tenant.get(t_id, {}).get("total_tokens", 0)
        if limit <= 0:
            return {"allowed": True, "tenant_id": t_id, "used": used, "limit": 0, "remaining": -1}
        remaining = max(0, limit - used)
        return {"allowed": used < limit, "tenant_id": t_id, "used": used, "limit": limit, "remaining": remaining}

    def get_telemetry(self) -> Dict[str, Any]:
        return {
            "providers": self.get_available_providers(),
            "usage_by_tenant": self.usage_by_tenant,
            "failover_count": len(self.failover_events),
            "recent_failovers": self.failover_events[-10:],
        }
