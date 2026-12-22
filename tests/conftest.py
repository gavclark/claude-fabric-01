from copy import deepcopy

import pytest

CUSTOMER = {
    "entity": "crm.customer",
    "owner": "sales-data",
    "source": {"pattern": "csv", "columns": ["id", "name", "status", "modified_at"]},
    "business_key": ["id"],
    "personal_columns": ["name"],
    "silver": {
        "transforms": [
            {"trim": ["id", "status"]},
            {"cast": {"id": "int", "modified_at": "timestamp"}},
            {"redact": ["name"]},
            {"deduplicate": {"order_by": "modified_at"}},
        ]
    },
}


@pytest.fixture
def customer() -> dict:
    """Return a valid entity that a test can change freely."""
    return deepcopy(CUSTOMER)
