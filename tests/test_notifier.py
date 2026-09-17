from unittest.mock import MagicMock, patch

import pytest

from agents.notifier import (
    deduplicate_matches,
    format_match_email,
    format_sponsorship_signal,
    send_daily_digest,
)


def test_zero_dol_history_is_labeled_without_excluding_opt_candidate():
    match = {
        "title": "AI Engineer",
        "description": "Must be authorized to work in the United States.",
        "total_approvals": 0,
    }

    signal = format_sponsorship_signal(match)

    assert "no DOL sponsorship history" in signal
    assert "OPT/STEM OPT may work now" in signal
    assert "unconfirmed" in signal


def test_explicit_jd_sponsorship_takes_priority_over_missing_history():
    match = {
        "title": "Backend Engineer",
        "description": "Visa sponsorship is available for qualified candidates.",
        "total_approvals": 0,
    }

    assert format_sponsorship_signal(match).startswith(
        "JD indicates sponsorship support"
    )


def test_dol_history_is_context_not_an_eligibility_claim():
    match = {
        "title": "Software Engineer",
        "description": "Must be authorized to work in the United States.",
        "total_approvals": 12,
        "approval_rate": 75,
    }

    signal = format_sponsorship_signal(match)

    assert "DOL history: 12 approvals (75.0%)" in signal
    assert "Confirm future sponsorship" in signal


def test_email_escapes_ats_controlled_text():
    html = format_match_email(
        [
            {
                "title": "Engineer <script>alert(1)</script>",
                "employer_name": "New Startup",
                "location": "Remote - US",
                "llama_score": 80,
                "resume_profile": "SDE",
                "description": "Must be authorized to work in the US.",
                "llama_reasoning": "Good match",
                "job_url": "https://example.com/job?a=1&b=2",
                "total_approvals": 0,
            }
        ]
    )

    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "a=1&amp;b=2" in html


def test_email_normalizes_previously_stored_workday_link():
    html = format_match_email(
        [
            {
                "title": "Software Engineer",
                "employer_name": "NVIDIA",
                "location": "Santa Clara, CA",
                "llama_score": 90,
                "description": "Build distributed services.",
                "job_url": (
                    "https://nvidia.wd5.myworkdayjobs.com/job/"
                    "US-CA-Santa-Clara/Software-Engineer_JR2023749"
                ),
            }
        ]
    )

    assert (
        "https://nvidia.wd5.myworkdayjobs.com/en-US/"
        "NVIDIAExternalCareerSite/job/Software-Engineer_JR2023749"
    ) in html


def test_digest_collapses_same_job_across_resume_profiles():
    matches = [
        {
            "id": 1,
            "job_id": 10,
            "title": "Backend Engineer",
            "employer_name": "Acme",
            "description": "Build APIs",
            "llama_score": 88,
            "resume_profile": "Agentic AI",
        },
        {
            "id": 2,
            "job_id": 10,
            "title": "Backend Engineer",
            "employer_name": "Acme",
            "description": "Build APIs",
            "llama_score": 82,
            "resume_profile": "SDE",
        },
    ]

    unique = deduplicate_matches(matches)

    assert len(unique) == 1
    assert unique[0]["llama_score"] == 88
    assert unique[0]["match_ids"] == [1, 2]
    assert unique[0]["resume_profile"] == "Agentic AI + SDE"


def test_digest_retires_ineligible_pending_matches():
    client = MagicMock()
    client.get_unnotified_matches.return_value = [
        {
            "id": 9,
            "title": "Software Engineer",
            "location": "Berlin, Germany",
            "description": "Build distributed services.",
        }
    ]
    client.mark_as_notified.return_value = True

    with patch("agents.notifier.get_supabase_client", return_value=client), patch(
        "agents.notifier.send_email"
    ) as send_email:
        send_daily_digest()

    client.mark_as_notified.assert_called_once_with([9])
    send_email.assert_not_called()


def test_digest_fails_workflow_when_smtp_rejects_message():
    client = MagicMock()
    client.get_unnotified_matches.return_value = [
        {
            "id": 10,
            "job_id": 20,
            "title": "Software Engineer",
            "employer_name": "Acme",
            "location": "Remote - US",
            "description": "Build distributed services in the United States.",
            "llama_score": 85,
            "resume_profile": "SDE",
        }
    ]

    with patch("agents.notifier.get_supabase_client", return_value=client), patch(
        "agents.notifier.send_email", return_value=False
    ), patch.dict("os.environ", {"NOTIFICATION_EMAIL": "candidate@example.com"}):
        with pytest.raises(RuntimeError, match="SMTP did not accept"):
            send_daily_digest()

    client.mark_as_notified.assert_not_called()
