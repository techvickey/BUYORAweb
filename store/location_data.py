"""
NEXORA Curated Indian Location Intelligence Database
Contains major Indian cities, states, union territories, and colloquial aliases.
"""

INDIAN_STATES = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh",
    "Goa", "Gujarat", "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka",
    "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram",
    "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu",
    "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal",
    "Andaman and Nicobar Islands", "Chandigarh", "Dadra and Nagar Haveli and Daman and Diu",
    "Delhi", "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry"
]

INDIAN_CITIES = [
    # Tamil Nadu
    {"city": "Chennai", "state": "Tamil Nadu", "aliases": ["Madras", "Che"]},
    {"city": "Coimbatore", "state": "Tamil Nadu", "aliases": ["Kovai", "Coim"]},
    {"city": "Madurai", "state": "Tamil Nadu", "aliases": ["Mdu", "Temple City"]},
    {"city": "Tiruchirappalli", "state": "Tamil Nadu", "aliases": ["Trichy", "Tiruchi"]},
    {"city": "Salem", "state": "Tamil Nadu", "aliases": ["Slm"]},
    {"city": "Tirunelveli", "state": "Tamil Nadu", "aliases": ["Nellai"]},
    {"city": "Tiruppur", "state": "Tamil Nadu", "aliases": ["Knit City"]},
    {"city": "Erode", "state": "Tamil Nadu", "aliases": ["Turmeric City"]},
    {"city": "Vellore", "state": "Tamil Nadu", "aliases": ["Vlr"]},
    {"city": "Thoothukudi", "state": "Tamil Nadu", "aliases": ["Tuticorin", "Pearl City"]},
    {"city": "Dindigul", "state": "Tamil Nadu", "aliases": ["Dgl", "Lock City"]},
    {"city": "Thanjavur", "state": "Tamil Nadu", "aliases": ["Tanjore"]},
    {"city": "Ranipet", "state": "Tamil Nadu", "aliases": []},
    {"city": "Sivakasi", "state": "Tamil Nadu", "aliases": ["Fireworks City"]},
    {"city": "Karur", "state": "Tamil Nadu", "aliases": ["Textile City"]},
    {"city": "Udhagamandalam", "state": "Tamil Nadu", "aliases": ["Ooty"]},
    {"city": "Hosur", "state": "Tamil Nadu", "aliases": []},
    {"city": "Nagercoil", "state": "Tamil Nadu", "aliases": ["Kanyakumari"]},
    {"city": "Kanchipuram", "state": "Tamil Nadu", "aliases": ["Silk City"]},
    {"city": "Karaikkudi", "state": "Tamil Nadu", "aliases": ["Chettinad"]},
    {"city": "Neyveli", "state": "Tamil Nadu", "aliases": []},
    {"city": "Cuddalore", "state": "Tamil Nadu", "aliases": []},
    {"city": "Kumbakonam", "state": "Tamil Nadu", "aliases": []},
    {"city": "Tiruvannamalai", "state": "Tamil Nadu", "aliases": []},
    {"city": "Pollachi", "state": "Tamil Nadu", "aliases": []},
    {"city": "Rajapalayam", "state": "Tamil Nadu", "aliases": []},
    {"city": "Pudukkottai", "state": "Tamil Nadu", "aliases": []},
    {"city": "Namakkal", "state": "Tamil Nadu", "aliases": ["Egg City"]},
    {"city": "Theni", "state": "Tamil Nadu", "aliases": []},

    # Karnataka
    {"city": "Bengaluru", "state": "Karnataka", "aliases": ["Bangalore", "Silicon Valley", "Blr"]},
    {"city": "Mysuru", "state": "Karnataka", "aliases": ["Mysore"]},
    {"city": "Hubballi-Dharwad", "state": "Karnataka", "aliases": ["Hubli"]},
    {"city": "Mangaluru", "state": "Karnataka", "aliases": ["Mangalore"]},
    {"city": "Belagavi", "state": "Karnataka", "aliases": ["Belgaum"]},
    {"city": "Kalaburagi", "state": "Karnataka", "aliases": ["Gulbarga"]},
    {"city": "Davanagere", "state": "Karnataka", "aliases": []},
    {"city": "Ballari", "state": "Karnataka", "aliases": ["Bellary"]},
    {"city": "Vijayapura", "state": "Karnataka", "aliases": ["Bijapur"]},
    {"city": "Shivamogga", "state": "Karnataka", "aliases": ["Shimoga"]},
    {"city": "Tumakuru", "state": "Karnataka", "aliases": ["Tumkur"]},
    {"city": "Udupi", "state": "Karnataka", "aliases": []},

    # Maharashtra
    {"city": "Mumbai", "state": "Maharashtra", "aliases": ["Bombay", "Maximum City", "Bom"]},
    {"city": "Pune", "state": "Maharashtra", "aliases": ["Poona"]},
    {"city": "Nagpur", "state": "Maharashtra", "aliases": ["Orange City"]},
    {"city": "Thane", "state": "Maharashtra", "aliases": []},
    {"city": "Nashik", "state": "Maharashtra", "aliases": ["Nasik", "Wine Capital"]},
    {"city": "Kalyan-Dombivli", "state": "Maharashtra", "aliases": []},
    {"city": "Vasai-Virar", "state": "Maharashtra", "aliases": []},
    {"city": "Chhatrapati Sambhajinagar", "state": "Maharashtra", "aliases": ["Aurangabad"]},
    {"city": "Navi Mumbai", "state": "Maharashtra", "aliases": ["New Bombay"]},
    {"city": "Solapur", "state": "Maharashtra", "aliases": []},
    {"city": "Kolhapur", "state": "Maharashtra", "aliases": []},
    {"city": "Amravati", "state": "Maharashtra", "aliases": []},
    {"city": "Panvel", "state": "Maharashtra", "aliases": []},

    # Kerala
    {"city": "Thiruvananthapuram", "state": "Kerala", "aliases": ["Trivandrum", "Tvm"]},
    {"city": "Kochi", "state": "Kerala", "aliases": ["Cochin", "Ernakulam"]},
    {"city": "Kozhikode", "state": "Kerala", "aliases": ["Calicut"]},
    {"city": "Kollam", "state": "Kerala", "aliases": ["Quilon"]},
    {"city": "Thrissur", "state": "Kerala", "aliases": ["Trichur"]},
    {"city": "Kannur", "state": "Kerala", "aliases": ["Cannanore"]},
    {"city": "Alappuzha", "state": "Kerala", "aliases": ["Alleppey"]},
    {"city": "Kottayam", "state": "Kerala", "aliases": []},
    {"city": "Palakkad", "state": "Kerala", "aliases": ["Palghat"]},

    # Delhi & NCR
    {"city": "Delhi", "state": "Delhi", "aliases": ["Old Delhi", "Dilli"]},
    {"city": "New Delhi", "state": "Delhi", "aliases": ["Capital"]},
    {"city": "Noida", "state": "Uttar Pradesh", "aliases": []},
    {"city": "Greater Noida", "state": "Uttar Pradesh", "aliases": []},
    {"city": "Gurugram", "state": "Haryana", "aliases": ["Gurgaon", "Ggn"]},
    {"city": "Faridabad", "state": "Haryana", "aliases": []},
    {"city": "Ghaziabad", "state": "Uttar Pradesh", "aliases": []},

    # Telangana & Andhra Pradesh
    {"city": "Hyderabad", "state": "Telangana", "aliases": ["Cyberabad", "Hyd"]},
    {"city": "Warangal", "state": "Telangana", "aliases": []},
    {"city": "Nizamabad", "state": "Telangana", "aliases": []},
    {"city": "Visakhapatnam", "state": "Andhra Pradesh", "aliases": ["Vizag"]},
    {"city": "Vijayawada", "state": "Andhra Pradesh", "aliases": ["Bezawada"]},
    {"city": "Guntur", "state": "Andhra Pradesh", "aliases": []},
    {"city": "Nellore", "state": "Andhra Pradesh", "aliases": []},
    {"city": "Kurnool", "state": "Andhra Pradesh", "aliases": []},
    {"city": "Rajahmundry", "state": "Andhra Pradesh", "aliases": []},
    {"city": "Tirupati", "state": "Andhra Pradesh", "aliases": []},

    # Gujarat
    {"city": "Ahmedabad", "state": "Gujarat", "aliases": ["Amdavad"]},
    {"city": "Surat", "state": "Gujarat", "aliases": ["Diamond City"]},
    {"city": "Vadodara", "state": "Gujarat", "aliases": ["Baroda"]},
    {"city": "Rajkot", "state": "Gujarat", "aliases": []},
    {"city": "Bhavnagar", "state": "Gujarat", "aliases": []},
    {"city": "Jamnagar", "state": "Gujarat", "aliases": []},
    {"city": "Gandhinagar", "state": "Gujarat", "aliases": []},

    # Rajasthan
    {"city": "Jaipur", "state": "Rajasthan", "aliases": ["Pink City"]},
    {"city": "Jodhpur", "state": "Rajasthan", "aliases": ["Blue City"]},
    {"city": "Kota", "state": "Rajasthan", "aliases": []},
    {"city": "Bikaner", "state": "Rajasthan", "aliases": []},
    {"city": "Udaipur", "state": "Rajasthan", "aliases": ["City of Lakes"]},
    {"city": "Ajmer", "state": "Rajasthan", "aliases": []},

    # Uttar Pradesh
    {"city": "Lucknow", "state": "Uttar Pradesh", "aliases": ["City of Nawabs"]},
    {"city": "Kanpur", "state": "Uttar Pradesh", "aliases": ["Cawnpore"]},
    {"city": "Agra", "state": "Uttar Pradesh", "aliases": ["Taj City"]},
    {"city": "Varanasi", "state": "Uttar Pradesh", "aliases": ["Banaras", "Kashi"]},
    {"city": "Prayagraj", "state": "Uttar Pradesh", "aliases": ["Allahabad"]},
    {"city": "Meerut", "state": "Uttar Pradesh", "aliases": []},
    {"city": "Bareilly", "state": "Uttar Pradesh", "aliases": []},
    {"city": "Aligarh", "state": "Uttar Pradesh", "aliases": []},
    {"city": "Gorakhpur", "state": "Uttar Pradesh", "aliases": []},
    {"city": "Ayodhya", "state": "Uttar Pradesh", "aliases": ["Faizabad"]},

    # West Bengal
    {"city": "Kolkata", "state": "West Bengal", "aliases": ["Calcutta", "City of Joy"]},
    {"city": "Howrah", "state": "West Bengal", "aliases": []},
    {"city": "Durgapur", "state": "West Bengal", "aliases": []},
    {"city": "Asansol", "state": "West Bengal", "aliases": []},
    {"city": "Siliguri", "state": "West Bengal", "aliases": []},

    # Punjab & Haryana & Chandigarh
    {"city": "Chandigarh", "state": "Chandigarh", "aliases": ["City Beautiful"]},
    {"city": "Ludhiana", "state": "Punjab", "aliases": []},
    {"city": "Amritsar", "state": "Punjab", "aliases": ["Golden City"]},
    {"city": "Jalandhar", "state": "Punjab", "aliases": []},
    {"city": "Panipat", "state": "Haryana", "aliases": []},
    {"city": "Ambala", "state": "Haryana", "aliases": []},

    # Madhya Pradesh
    {"city": "Indore", "state": "Madhya Pradesh", "aliases": ["Cleanest City"]},
    {"city": "Bhopal", "state": "Madhya Pradesh", "aliases": ["City of Lakes"]},
    {"city": "Jabalpur", "state": "Madhya Pradesh", "aliases": []},
    {"city": "Gwalior", "state": "Madhya Pradesh", "aliases": []},

    # Bihar & Jharkhand
    {"city": "Patna", "state": "Bihar", "aliases": ["Pataliputra"]},
    {"city": "Gaya", "state": "Bihar", "aliases": []},
    {"city": "Ranchi", "state": "Jharkhand", "aliases": []},
    {"city": "Jamshedpur", "state": "Jharkhand", "aliases": ["Tatanagar"]},
    {"city": "Dhanbad", "state": "Jharkhand", "aliases": ["Coal Capital"]},

    # Odisha & Chhattisgarh
    {"city": "Bhubaneswar", "state": "Odisha", "aliases": ["Temple City"]},
    {"city": "Cuttack", "state": "Odisha", "aliases": ["Silver City"]},
    {"city": "Puri", "state": "Odisha", "aliases": []},
    {"city": "Raipur", "state": "Chhattisgarh", "aliases": []},
    {"city": "Bhilai", "state": "Chhattisgarh", "aliases": []},

    # Assam & North East & Uttarakhand & Goa
    {"city": "Guwahati", "state": "Assam", "aliases": []},
    {"city": "Dehradun", "state": "Uttarakhand", "aliases": ["Doon"]},
    {"city": "Haridwar", "state": "Uttarakhand", "aliases": []},
    {"city": "Shimla", "state": "Himachal Pradesh", "aliases": []},
    {"city": "Srinagar", "state": "Jammu and Kashmir", "aliases": []},
    {"city": "Panaji", "state": "Goa", "aliases": ["Panjim"]},
    {"city": "Puducherry", "state": "Puducherry", "aliases": ["Pondicherry"]}
]

def search_local_locations(query: str, field_type: str = "city"):
    """
    Fast fuzzy and alias matching for Indian locations.
    """
    q = query.strip().lower()
    if len(q) < 2:
        return []

    results = []
    seen = set()

    if field_type == "state":
        for st in INDIAN_STATES:
            s_low = st.lower()
            if s_low.startswith(q):
                results.append({"state": st, "city": "", "note": "State/Province match"})
                seen.add(st)
        for st in INDIAN_STATES:
            if st not in seen and q in st.lower():
                results.append({"state": st, "city": "", "note": "State/Province match"})
                seen.add(st)
        return results[:6]

    # Field is City
    # 1. Check exact prefix match on city
    for item in INDIAN_CITIES:
        c_low = item["city"].lower()
        if c_low.startswith(q):
            results.append({
                "city": item["city"],
                "state": item["state"],
                "note": "Exact match"
            })
            seen.add(item["city"])

    # 2. Check aliases (e.g. Kovai -> Coimbatore, Trichy -> Tiruchirappalli)
    for item in INDIAN_CITIES:
        if item["city"] in seen:
            continue
        for alias in item.get("aliases", []):
            if alias.lower().startswith(q) or q in alias.lower():
                results.append({
                    "city": item["city"],
                    "state": item["state"],
                    "note": f"Alias: {alias}"
                })
                seen.add(item["city"])
                break

    # 3. Check substring match
    for item in INDIAN_CITIES:
        if item["city"] in seen:
            continue
        if q in item["city"].lower() or q in item["state"].lower():
            results.append({
                "city": item["city"],
                "state": item["state"],
                "note": "Substring match"
            })
            seen.add(item["city"])

    return results[:6]
