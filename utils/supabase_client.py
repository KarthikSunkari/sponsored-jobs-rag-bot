"""
Supabase client utility with pgvector support.
"""
import os
from typing import Optional, List, Dict, Any
from supabase import create_client, Client
from supabase.lib.client_options import ClientOptions
from dotenv import load_dotenv

load_dotenv()


class SupabaseClient:
    """Wrapper for Supabase client with helper methods."""
    
    def __init__(self):
        url = os.getenv("SUPABASE_URL")
        key = os.getenv("SUPABASE_SERVICE_KEY") or os.getenv("SUPABASE_KEY")
        
        if not url or not key:
            raise ValueError(
                "SUPABASE_URL and SUPABASE_SERVICE_KEY (or SUPABASE_KEY) must be set"
            )
        
        query_timeout = float(os.getenv("SUPABASE_QUERY_TIMEOUT_SECONDS", "30"))
        self.client: Client = create_client(
            url,
            key,
            options=ClientOptions(postgrest_client_timeout=query_timeout),
        )
    
    def insert_company(self, company_data: Dict[str, Any]) -> Optional[Dict]:
        """Insert or update company sponsorship data."""
        try:
            result = self.client.table("companies").upsert(
                company_data,
                on_conflict="employer_name"
            ).execute()
            return result.data[0] if result.data else None
        except Exception as e:
            print(f"Error inserting company: {e}")
            return None

    def upsert_companies(self, companies: List[Dict[str, Any]]) -> int:
        """Upsert a batch of sponsorship companies."""
        try:
            result = self.client.table("companies").upsert(
                companies,
                on_conflict="employer_name"
            ).execute()
            return len(result.data or [])
        except Exception as e:
            print(f"Error upserting company batch: {e}")
            return 0

    def get_all_companies(self, page_size: int = 1000) -> List[Dict]:
        """Fetch all companies in pages for quarterly data merging."""
        companies = []
        start = 0
        while True:
            result = self.client.table("companies").select(
                "employer_name,naics_code,h1b_approvals,h1b_denials"
            ).range(start, start + page_size - 1).execute()
            page = result.data or []
            companies.extend(page)
            if len(page) < page_size:
                return companies
            start += page_size
    
    def get_company_by_name(self, employer_name: str) -> Optional[Dict]:
        """Get company by employer name."""
        try:
            result = self.client.table("companies").select("*").eq(
                "employer_name", employer_name
            ).execute()
            return result.data[0] if result.data else None
        except Exception as e:
            print(f"Error fetching company: {e}")
            return None
    
    def insert_job(self, job_data: Dict[str, Any]) -> Optional[Dict]:
        """Insert job listing."""
        try:
            result = self.client.table("jobs").insert(job_data).execute()
            return result.data[0] if result.data else None
        except Exception as e:
            print(f"Error inserting job: {e}")
            return None
    
    def insert_job_embedding(self, job_id: int, embedding: List[float]) -> Optional[Dict]:
        """Insert job embedding vector."""
        try:
            result = self.client.table("job_embeddings").insert({
                "job_id": job_id,
                "embedding": embedding
            }).execute()
            return result.data[0] if result.data else None
        except Exception as e:
            print(f"Error inserting embedding: {e}")
            return None
    
    def get_sponsorship_companies(self, min_approval_rate: float = 70.0) -> List[Dict]:
        """Get companies with good sponsorship track record."""
        try:
            result = self.client.table("sponsorship_companies").select("*").execute()
            return result.data
        except Exception as e:
            print(f"Error fetching sponsorship companies: {e}")
            return []
    
    def search_similar_jobs(
        self, 
        resume_embedding: List[float], 
        limit: int = 50,
        threshold: float = 0.4,
    ) -> List[Dict]:
        """Search for similar jobs using vector similarity."""
        try:
            # Using RPC for vector similarity search
            result = self.client.rpc(
                "match_jobs",
                {
                    "query_embedding": resume_embedding,
                    "match_threshold": threshold,
                    "match_count": limit
                }
            ).execute()
            return result.data
        except Exception as e:
            print(f"Error searching similar jobs: {e}")
            return []
    
    def insert_job_match(self, match_data: Dict[str, Any]) -> Optional[Dict]:
        """Insert or refresh a match for a resume/job pair."""
        try:
            result = self.client.table("job_matches").upsert(
                match_data,
                on_conflict="job_id,resume_id"
            ).execute()
            return result.data[0] if result.data else None
        except Exception as e:
            print(f"Error inserting job match: {e}")
            return None
    
    def get_unnotified_matches(self, min_score: int = 80) -> List[Dict]:
        """Get unnotified matches without gating on historical DOL activity."""
        page_size = int(os.getenv("SUPABASE_NOTIFICATION_PAGE_SIZE", "100"))
        rows = []
        start = 0
        while True:
            result = self.client.table("job_matches").select(
                "id,job_id,cosine_similarity,llama_score,llama_reasoning,"
                "is_notified,matched_at,"
                "jobs!inner(title,location,job_url,description,"
                "companies(employer_name,approval_rate,total_approvals,"
                "h1b_approvals,perm_approvals,lca_approvals)),"
                "user_resume!inner(profile_name)"
            ).eq(
                "is_notified", False
            ).gte("llama_score", min_score).order(
                "llama_score", desc=True
            ).order("id").range(
                start, start + page_size - 1
            ).execute()
            page = result.data or []
            if not page:
                break
            rows.extend(page)
            # Advance by what the server actually returned because the project
            # may impose a lower maximum-row limit than our requested page.
            start += len(page)

        matches = []
        for row in rows:
            job = row.get("jobs") or {}
            company = job.get("companies") or {}
            resume = row.get("user_resume") or {}
            matches.append({
                **{k: v for k, v in row.items() if k not in {"jobs", "user_resume"}},
                "title": job.get("title"),
                "location": job.get("location"),
                "job_url": job.get("job_url"),
                "description": job.get("description", ""),
                "employer_name": company.get("employer_name") or "Unknown company",
                "approval_rate": company.get("approval_rate") or 0,
                "total_approvals": company.get("total_approvals") or 0,
                "h1b_approvals": company.get("h1b_approvals") or 0,
                "perm_approvals": company.get("perm_approvals") or 0,
                "lca_approvals": company.get("lca_approvals") or 0,
                "resume_profile": resume.get("profile_name") or "Default",
            })
        return matches
    
    def mark_as_notified(self, match_ids: List[int]) -> bool:
        """Mark matches as notified."""
        try:
            self.client.table("job_matches").update({
                "is_notified": True
            }).in_("id", match_ids).execute()
            return True
        except Exception as e:
            print(f"Error marking as notified: {e}")
            return False


# Singleton instance
_supabase_client: Optional[SupabaseClient] = None


def get_supabase_client() -> SupabaseClient:
    """Get or create Supabase client singleton."""
    global _supabase_client
    if _supabase_client is None:
        _supabase_client = SupabaseClient()
    return _supabase_client
