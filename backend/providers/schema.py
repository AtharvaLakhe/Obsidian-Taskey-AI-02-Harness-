"""JSON Schema handed to Olostep llm_extract. Top level must be an object."""

HOTEL_LIST_SCHEMA = {
    "type": "object",
    "properties": {
        "hotels": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Property name exactly as shown"},
                    "price_total": {"type": "number", "description": "Total stay price shown for the whole stay, digits only"},
                    "price_currency": {"type": "string", "description": "Currency code or symbol shown"},
                    "price_label": {"type": "string", "description": "Verbatim price text, e.g. 'INR 58,000 total'"},
                    "rating": {"type": "number", "description": "Review score as shown"},
                    "rating_scale": {"type": "number", "description": "Max of the rating scale, 5 or 10"},
                    "review_count": {"type": "integer"},
                    "room_type": {"type": "string"},
                    "address_area": {"type": "string", "description": "Neighbourhood or district shown"},
                    "distance_text": {"type": "string", "description": "Distance from centre as shown"},
                    "breakfast_included": {"type": "boolean"},
                    "free_cancellation": {"type": "boolean"},
                    "taxes_and_charges_text": {"type": "string", "description": "Verbatim text about additional taxes and charges, empty if absent"},
                    "url": {"type": "string", "description": "Link to the property page"},
                },
                "required": ["name"],
            },
        }
    },
    "required": ["hotels"],
}
