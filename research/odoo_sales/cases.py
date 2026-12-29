"""Job boundaries are entered before observing Odoo. A and B are separate companies."""

KEYS = [f"{co}.{owner}" for co in "AB" for owner in ("self", "pool", "peer")]
A = KEYS[:2]
AB = A + KEYS[3:5]
CARDS = [
    ("C01", "own", "A", A[:1]),
    ("C02", "own", "A", A),
    ("C03", "all", "A", A),
    ("C04", "all", "AB", A),
    ("C05", "own", "AB", A),
    ("C06", "own", "AB", AB),
    ("C07", "none", "A", A),
    ("C08", "own", "A", AB),
]


def card(code, role, companies, required):
    return {
        "id": code,
        "role": role,
        "companies": list(companies),
        "required": required,
        "nominal": [
            k
            for k in KEYS
            if k[0] in companies and (role == "all" or role == "own" and k.endswith(".self"))
        ],
    }


def transitions():
    """Lower sales one notch, remove the finance group, or remove B. Never combine actions."""
    down = {"all": "own", "own": "none"}
    for companies in ("A", "AB"):
        for finance in ("none", "invoice", "readonly"):
            for sales in ("none", "own", "all"):
                start = (sales, finance, companies)
                if sales in down:
                    yield start, (down[sales], finance, companies)
                if finance != "none":
                    yield start, (sales, "none", companies)
                if companies == "AB":
                    yield start, (sales, finance, "A")
