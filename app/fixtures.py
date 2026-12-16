POLICY = {
    "id": "SYN-POLICY-001",
    "title": "Synthetic dispute handling policy (not Patelco policy or legal advice)",
    "rules": [
        "All recommendations require human approval; no autonomous financial action.",
        "An unfamiliar merchant plus a synthetic location anomaly warrants investigation.",
        "Matching settled charges may indicate a duplicate; obtain merchant evidence.",
        "Missing evidence or conflicting facts requires requesting information or escalation.",
        "Never promise reimbursement, assert fraud, or invent regulatory deadlines.",
    ],
}

SCENARIOS = {
    "unauthorized": {
        "title": "Unrecognized card transaction",
        "member_alias": "SYN-MEMBER-1042",
        "narrative": "I do not recognize this purchase. My synthetic card is still with me.",
        "amount": "248.75",
        "currency": "USD",
        "evidence": [
            {"id": "TX-101", "fact": "Synthetic settled purchase at SAMPLE ELECTRONICS, $248.75."},
            {
                "id": "SIG-101",
                "fact": "Synthetic transaction location differs from member profile.",
            },
            {"id": "MEM-101", "fact": "Member reports possession of the synthetic card."},
        ],
    },
    "duplicate": {
        "title": "Possible duplicate merchant charge",
        "member_alias": "SYN-MEMBER-2088",
        "narrative": "The same synthetic grocery purchase appears twice.",
        "amount": "86.40",
        "currency": "USD",
        "evidence": [
            {"id": "TX-201", "fact": "Synthetic settled grocery charge, $86.40, reference SYN-A."},
            {"id": "TX-202", "fact": "Synthetic settled grocery charge, $86.40, reference SYN-B."},
            {"id": "SIG-201", "fact": "Same merchant and date; receipt not supplied."},
        ],
    },
    "complex": {
        "title": "Conflicting evidence / specialist escalation",
        "member_alias": "SYN-MEMBER-3099",
        "narrative": "I might have authorized a subscription, but the final amount is unclear.",
        "amount": "1250.00",
        "currency": "USD",
        "evidence": [
            {"id": "TX-301", "fact": "Synthetic subscription charge for $1250.00."},
            {"id": "SIG-301", "fact": "Authorization and settlement details conflict."},
            {"id": "DOC-301", "fact": "Merchant agreement and receipt are missing."},
        ],
    },
}
