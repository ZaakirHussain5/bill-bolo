"""Indian states and union territories, for GST place of supply."""

from __future__ import annotations

import re

STATES: tuple[str, ...] = (
    "Andhra Pradesh",
    "Arunachal Pradesh",
    "Assam",
    "Bihar",
    "Chhattisgarh",
    "Goa",
    "Gujarat",
    "Haryana",
    "Himachal Pradesh",
    "Jharkhand",
    "Karnataka",
    "Kerala",
    "Madhya Pradesh",
    "Maharashtra",
    "Manipur",
    "Meghalaya",
    "Mizoram",
    "Nagaland",
    "Odisha",
    "Punjab",
    "Rajasthan",
    "Sikkim",
    "Tamil Nadu",
    "Telangana",
    "Tripura",
    "Uttar Pradesh",
    "Uttarakhand",
    "West Bengal",
    "Andaman and Nicobar Islands",
    "Chandigarh",
    "Dadra and Nagar Haveli and Daman and Diu",
    "Delhi",
    "Jammu and Kashmir",
    "Ladakh",
    "Lakshadweep",
    "Puducherry",
)

# Spoken or typed variants, including Devanagari names the transliterator mangles.
ALIASES: dict[str, str] = {
    "orissa": "Odisha",
    "pondicherry": "Puducherry",
    "pondicheri": "Puducherry",
    "tamilnadu": "Tamil Nadu",
    "new delhi": "Delhi",
    "dilli": "Delhi",
    "nct of delhi": "Delhi",
    "dadra and nagar haveli": "Dadra and Nagar Haveli and Daman and Diu",
    "daman and diu": "Dadra and Nagar Haveli and Daman and Diu",
    "andaman": "Andaman and Nicobar Islands",
    "आंध्र प्रदेश": "Andhra Pradesh",
    "आन्ध्र प्रदेश": "Andhra Pradesh",
    "अरुणाचल प्रदेश": "Arunachal Pradesh",
    "असम": "Assam",
    "बिहार": "Bihar",
    "छत्तीसगढ़": "Chhattisgarh",
    "छत्तीसगढ": "Chhattisgarh",
    "गोवा": "Goa",
    "गुजरात": "Gujarat",
    "हरियाणा": "Haryana",
    "हिमाचल प्रदेश": "Himachal Pradesh",
    "झारखंड": "Jharkhand",
    "झारखण्ड": "Jharkhand",
    "कर्नाटक": "Karnataka",
    "केरल": "Kerala",
    "मध्य प्रदेश": "Madhya Pradesh",
    "महाराष्ट्र": "Maharashtra",
    "मणिपुर": "Manipur",
    "मेघालय": "Meghalaya",
    "मिजोरम": "Mizoram",
    "मिज़ोरम": "Mizoram",
    "नागालैंड": "Nagaland",
    "नागालैण्ड": "Nagaland",
    "ओडिशा": "Odisha",
    "उड़ीसा": "Odisha",
    "पंजाब": "Punjab",
    "राजस्थान": "Rajasthan",
    "सिक्किम": "Sikkim",
    "तमिलनाडु": "Tamil Nadu",
    "तमिल नाडु": "Tamil Nadu",
    "तेलंगाना": "Telangana",
    "त्रिपुरा": "Tripura",
    "उत्तर प्रदेश": "Uttar Pradesh",
    "उत्तराखंड": "Uttarakhand",
    "उत्तराखण्ड": "Uttarakhand",
    "पश्चिम बंगाल": "West Bengal",
    "चंडीगढ़": "Chandigarh",
    "चण्डीगढ़": "Chandigarh",
    "दिल्ली": "Delhi",
    "लद्दाख": "Ladakh",
    "पुडुचेरी": "Puducherry",
    "पांडिचेरी": "Puducherry",
    "जम्मू और कश्मीर": "Jammu and Kashmir",
    "जम्मू कश्मीर": "Jammu and Kashmir",
    "लक्षद्वीप": "Lakshadweep",
    "अंडमान": "Andaman and Nicobar Islands",
    "अण्डमान": "Andaman and Nicobar Islands",
}


def match_state(value: str) -> str | None:
    raw = re.sub(r"\s+", " ", (value or "").strip().lower())
    if not raw:
        return None
    compact = raw.replace(" ", "")
    for state in STATES:
        if state.lower() == raw or state.lower().replace(" ", "") == compact:
            return state
    if raw in ALIASES:
        return ALIASES[raw]
    if compact in ALIASES:
        return ALIASES[compact]
    return None
