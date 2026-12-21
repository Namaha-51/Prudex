"""Static tables the stages read: domain rules, blind-spot checklists, keywords, panel name pools, board and dedup tunables, retry limits."""
from engines.competitor_pool import HABIT as TIER_HABIT, MNC as TIER_MNC, STARTUP as TIER_STARTUP, TRAD as TIER_TRAD


DOMAIN_RULES: dict[str, dict] = {
    "QUICK_COMMERCE": {
        "customer_mode": "B2C", "business_model": "hyperlocal on-demand fulfilment", "unit_economic_law": "Order contribution must cover picker time, rider utilisation, dark-store fixed cost, refunds, and shrinkage.", "primary_constraint": "Dark-store density and rider utilisation determine whether speed creates margin or burns cash.",
        "friction_lenses": ["dark-store density", "picker throughput", "rider utilisation", "inventory accuracy", "basket contribution"], "metric_lenses": ["minutes from order to door", "items picked per labour hour", "rider orders per hour", "stock-out substitution rate", "contribution per order", "repeat order rate"], "competitor_lenses": ["quick-commerce networks", "neighbourhood kirana delivery", "food-delivery logistics"], "forbidden_mechanics": ["marketplace liquidity", "generic catalogue conversion"],
        "competitors": (("Zepto", 91), ("Blinkit", 94), ("Swiggy Instamart", 89), ("BigBasket Now", 78)),
        # Blind spots this kind of business often misses. Stage 3 audits the board against them;
        # they are never node titles.
        "blind_spots": ["shop or store rent you cannot get out of", "accident cover and labour rules for riders", "food that spoils before it sells", "a food licence (FSSAI) for every storage place", "buyers who only order when there is a discount"],
    },
    "B2B_SAAS": {
        "customer_mode": "B2B", "business_model": "recurring software workflow", "unit_economic_law": "Gross retention, expansion, CAC payback, and implementation cost decide whether subscriptions compound.", "primary_constraint": "A buyer must reach recurring workflow value before procurement, integration, and change fatigue stall adoption.",
        "friction_lenses": ["CAC payback", "gross retention", "implementation time", "seat activation", "procurement friction"], "metric_lenses": ["12-month CAC payback", "net revenue retention", "time to first value", "weekly active seats", "logo churn", "expansion rate"], "competitor_lenses": ["incumbent SaaS suites", "internal workflows", "budget-owner alternatives"], "forbidden_mechanics": ["dark-store throughput", "marketplace liquidity"],
        "competitors": (("Zoho", 89), ("Freshworks", 86), ("Keka", 74), ("Darwinbox", 82)),
        # Blind spots this kind of business often misses. Stage 3 audits the board against them;
        # they are never node titles.
        "blind_spots": ["the data-protection law (DPDP Act) on staff and customer details", "the work and cost of moving old records across", "security questions from the buyer's IT or accounts team", "free tools and Excel making any price look high", "losing the account when the one person who likes you leaves"],
    },
    "MARKETPLACE": {
        "customer_mode": "MULTI_SIDED", "business_model": "two-sided demand and supply network", "unit_economic_law": "Liquidity, fill rate, take rate, and trust must improve on both sides before network effects are real.", "primary_constraint": "Supply quality and demand density must meet in the same local or vertical market at the same time.",
        "friction_lenses": ["supply liquidity", "demand density", "match quality", "take rate", "trust and dispute resolution"], "metric_lenses": ["fill rate", "time to match", "active supply rate", "repeat demand rate", "take rate", "dispute resolution time"], "competitor_lenses": ["category marketplaces", "offline brokers", "direct bilateral trade"], "forbidden_mechanics": ["single-sided SaaS retention", "dark-store picker throughput"],
        "competitors": (("Urban Company", 86), ("Meesho", 87), ("IndiaMART", 83), ("Udaan", 79)),
        # Blind spots this kind of business often misses. Stage 3 audits the board against them;
        # they are never node titles.
        "blind_spots": ["buyers and sellers dealing directly after the first meeting", "who is responsible when a seller does bad work", "rules for holding other people's money", "sellers earning less than they do offline", "too few buyers or sellers in each new city"],
    },
    "HARDWARE_CAPEX": {
        "customer_mode": "B2B", "business_model": "capital equipment deployment", "unit_economic_law": "BOM cost, yield, installation time, warranty exposure, and working capital determine deployment viability.", "primary_constraint": "A technical promise is worthless if manufacturing, field installation, or servicing fails at scale.",
        "friction_lenses": ["BOM cost", "yield", "supply chain lead time", "installation cycle", "warranty exposure"], "metric_lenses": ["BOM variance", "production yield", "installation lead time", "field failure rate", "warranty cost", "working-capital days"], "competitor_lenses": ["incumbent equipment vendors", "manual equipment workflows", "import alternatives"], "forbidden_mechanics": ["DAU MAU", "social viral loops"],
        "competitors": (("Ather Energy", 80), ("Ola Electric", 82), ("Tata Technologies", 78), ("Amber Enterprises", 74)),
        # Blind spots this kind of business often misses. Stage 3 audits the board against them;
        # they are never node titles.
        "blind_spots": ["safety certificates (such as BIS) needed before sale", "import duty and long waits for parts", "repairs and replacements under warranty", "cash stuck in unsold stock", "buyers who need a loan to afford it"],
    },
    "DEEPTECH": {
        "customer_mode": "B2B", "business_model": "technical moat and long validation cycle", "unit_economic_law": "Technical performance, validation time, certification, and expensive deployment cycles determine survivability.", "primary_constraint": "The science must cross a buyer's validation and procurement threshold before capital runs out.",
        "friction_lenses": ["technical validation", "certification", "pilot cycle time", "procurement proof", "specialist talent"], "metric_lenses": ["validated performance delta", "pilot conversion time", "certification milestone", "deployment uptime", "technical support hours", "cash months per validation cycle"], "competitor_lenses": ["incumbent industrial systems", "research substitutes", "in-house engineering"], "forbidden_mechanics": ["instant consumer conversion", "generic CAC growth"],
        "competitors": (("Agnikul Cosmos", 75), ("Bellatrix Aerospace", 76), ("Detect Technologies", 78), ("Skyroot Aerospace", 80)),
        # Blind spots this kind of business often misses. Stage 3 audits the board against them;
        # they are never node titles.
        "blind_spots": ["the time official safety tests take", "free trials that never become paid orders", "finding and keeping specialist staff", "who owns the invention when a college helped build it", "export rules and slow government buying"],
    },
    "CONSUMER_SOCIAL": {
        "customer_mode": "B2C", "business_model": "consumer network and habit product", "unit_economic_law": "Retention, content or connection density, and organic referral must outrun paid acquisition.", "primary_constraint": "A user must encounter social value before novelty decays and the feed becomes empty.",
        "friction_lenses": ["Day-7 retention", "DAU MAU", "content density", "invitation loop", "trust and safety"], "metric_lenses": ["Day-7 retention", "DAU MAU", "weekly creator supply", "invites per active user", "feed session completion", "moderation response time"], "competitor_lenses": ["social networks", "creator platforms", "offline communities"], "forbidden_mechanics": ["enterprise procurement", "BOM supply chain"],
        "competitors": (("ShareChat", 80), ("Moj", 75), ("Koo", 60), ("Josh", 72)),
        # Blind spots this kind of business often misses. Stage 3 audits the board against them;
        # they are never node titles.
        "blind_spots": ["harmful posts and the IT Rules on removing them", "keeping children safe and checking age", "an empty app when the first people join", "charging people without driving them away", "depending on app stores and paid ads"],
    },
    "HYPERLOCAL_LOGISTICS": {
        "customer_mode": "B2B", "business_model": "last-mile logistics and fleet operations", "unit_economic_law": "Trip contribution, route density, driver utilisation, and cash reconciliation set the cost floor.", "primary_constraint": "The network must retain drivers and complete dense routes without exceptions swallowing dispatch capacity.",
        "friction_lenses": ["route density", "driver utilisation", "fuel cost", "proof of delivery", "cash settlement"], "metric_lenses": ["orders per route", "driver hours per completed stop", "cost per drop", "first-attempt success", "cash variance", "proof-of-delivery disputes"], "competitor_lenses": ["logistics networks", "fleet aggregators", "phone-based dispatch"], "forbidden_mechanics": ["marketplace take rate", "consumer social DAU"],
        "competitors": (("Porter", 82), ("Delhivery", 88), ("Shadowfax", 78), ("BlackBuck", 78)),
        # Blind spots this kind of business often misses. Stage 3 audits the board against them;
        # they are never node titles.
        "blind_spots": ["labour rules for drivers", "changes in fuel and vehicle costs", "cash on delivery going missing", "who pays for damaged or stolen goods", "too few stops close together outside the first area"],
    },
    "D2C_BRAND": {
        "customer_mode": "B2C", "business_model": "direct consumer brand", "unit_economic_law": "Contribution margin, repeat rate, CAC payback, returns, and inventory turns determine whether brand demand compounds.", "primary_constraint": "The product must earn repeat purchase before discounting and returns consume gross margin.",
        "friction_lenses": ["gross margin", "repeat purchase", "CAC payback", "return rate", "inventory turns"], "metric_lenses": ["contribution after marketing", "60-day repeat rate", "CAC payback", "return-to-origin rate", "inventory turns", "refund rate"], "competitor_lenses": ["D2C brands", "marketplace sellers", "offline retail"], "forbidden_mechanics": ["two-sided liquidity", "BOM certification"],
        "competitors": (("Mamaearth", 82), ("boAt", 84), ("Wakefit", 76), ("Nykaa", 88)),
        # Blind spots this kind of business often misses. Stage 3 audits the board against them;
        # they are never node titles.
        "blind_spots": ["returned parcels and unpaid cash-on-delivery orders", "other sellers undercutting you on Amazon and Flipkart", "label rules (FSSAI, BIS or Legal Metrology)", "stock that expires or does not sell", "online ads getting more expensive"],
    },
    "FINTECH": {
        "customer_mode": "B2B", "business_model": "regulated financial workflow", "unit_economic_law": "Trust, compliance cost, loss exposure, collection quality, and cost to serve determine margin.", "primary_constraint": "Regulatory and credit risk can erase apparent distribution progress overnight.",
        "friction_lenses": ["credit loss", "compliance", "collection quality", "fraud", "trust"], "metric_lenses": ["delinquency rate", "collection efficiency", "fraud loss", "cost per verified account", "time to settlement", "compliance exception rate"], "competitor_lenses": ["financial platforms", "banks", "manual ledger workflows"], "forbidden_mechanics": ["fashion conversion", "feed engagement"],
        "competitors": (("PhonePe", 92), ("Paytm", 88), ("Khatabook", 82), ("Pine Labs", 79)),
        # Blind spots this kind of business often misses. Stage 3 audits the board against them;
        # they are never node titles.
        "blind_spots": ["needing an RBI licence or a licensed partner", "responsibility for customers' money", "identity checks (KYC) and money-laundering rules", "fraud and reversed card payments", "loans not paid back and the cost of collecting them"],
    },
    "HEALTHTECH": {
        "customer_mode": "B2B", "business_model": "care delivery workflow", "unit_economic_law": "Staff time, care quality, patient retention, compliance, and reimbursement determine viability.", "primary_constraint": "A clinical workflow must reduce risk and delay without adding another front-desk burden.",
        "friction_lenses": ["care quality", "staff workflow", "patient trust", "data privacy", "no-show rate"], "metric_lenses": ["care turnaround time", "no-show rate", "staff minutes per patient", "follow-up completion", "record accuracy", "patient retention"], "competitor_lenses": ["health platforms", "hospital systems", "paper and WhatsApp workflows"], "forbidden_mechanics": ["generic marketplace liquidity", "dark-store density"],
        "competitors": (("Practo", 80), ("MediBuddy", 76), ("Eka Care", 70), ("Tata 1mg", 86)),
        # Blind spots this kind of business often misses. Stage 3 audits the board against them;
        # they are never node titles.
        "blind_spots": ["who is responsible if a patient is harmed", "patient privacy and permission to use records", "rules for online doctors and medicine sales", "extra work for doctors and staff", "whether insurance will pay for it"],
    },
    "EDTECH": {
        "customer_mode": "B2C", "business_model": "learning outcome and parent-funded adoption", "unit_economic_law": "Learning retention, payment completion, cohort engagement, and instructor efficiency determine durable demand.", "primary_constraint": "Parents and learners need proof of outcomes before free content and tuition substitutes win.",
        "friction_lenses": ["learning retention", "parent trust", "fee collection", "teacher workload", "free substitution"], "metric_lenses": ["lesson completion", "weekly learner retention", "parent renewal", "paid conversion", "teacher minutes per learner", "refund rate"], "competitor_lenses": ["edtech platforms", "tuition centres", "free content"], "forbidden_mechanics": ["enterprise seat expansion", "hardware BOM"],
        "competitors": (("Physics Wallah", 86), ("Unacademy", 82), ("Teachmint", 74), ("Classplus", 72)),
        # Blind spots this kind of business often misses. Stage 3 audits the board against them;
        # they are never node titles.
        "blind_spots": ["promising exam results you cannot prove", "parents asking for their money back", "free lessons on YouTube", "finding enough good teachers", "keeping children's details private"],
    },
    "GENERAL_BUSINESS": {
        "customer_mode": "B2B", "business_model": "validated operating business", "unit_economic_law": "A repeatable buyer problem must cover acquisition, delivery, and support before growth creates value.", "primary_constraint": "The founding team must find a concrete recurring workflow rather than sell a broad promise.",
        "friction_lenses": ["buyer urgency", "delivery cost", "repeat usage", "channel access", "support capacity"], "metric_lenses": ["paid pilot conversion", "time to first outcome", "cost to serve", "repeat workflow completion", "referral rate", "support minutes"], "competitor_lenses": ["local operating alternatives", "incumbent software", "manual coordination"], "forbidden_mechanics": ["generic ecommerce rules", "generic social metrics"],
        "competitors": (("Zoho", 89), ("Tally Solutions", 88), ("Khatabook", 82), ("Razorpay", 83)),
        # Blind spots this kind of business often misses. Stage 3 audits the board against them;
        # they are never node titles.
        "blind_spots": ["GST and local licences", "cash tied up in stock and in credit to buyers", "everything depending on the founder", "relying on one supplier", "busy and slow seasons"],
    },
}


DOMAIN_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("QUICK_COMMERCE", ("quick commerce", "quick-commerce", "10 minute", "15 minute", "instant delivery", "ultra fast grocery", "grocery delivery", "daily essentials", "dark store", "darkstore")),
    ("HARDWARE_CAPEX", ("hardware", "device", "sensor", "robot", "manufacturing equipment", "capex", "bom", "battery", "industrial equipment", "cold chain")),
    ("DEEPTECH", ("deeptech", "deep tech", "semiconductor", "aerospace", "biotech", "quantum", "industrial ai", "computer vision", "satellite", "remote sensing", "advanced materials", "robotics")),
    ("MARKETPLACE", ("marketplace", "two sided", "two-sided", "buyers and sellers", "supply and demand", "matchmaking",
                     "on demand", "walker", "dog walking", "pet care", "home services", "service providers", "freelancers", "book a")),
    ("HYPERLOCAL_LOGISTICS", ("logistics", "fleet", "dispatch", "last mile", "warehouse", "shipment", "driver")),
    ("FINTECH", ("fintech", "upi", "payment", "lending", "credit", "ledger", "invoice", "wallet", "insurance")),
    ("HEALTHTECH", ("healthtech", "health tech", "clinic", "patient", "doctor", "pharmacy", "medical")),
    ("EDTECH", ("edtech", "ed tech", "education", "learning", "tuition", "classroom", "student")),
    ("D2C_BRAND", ("d2c", "direct to consumer", "consumer brand", "skincare", "fashion brand", "beauty brand",
                   "packaged", "dairy", "fmcg", "food brand", "paneer", "snack brand")),
    ("CONSUMER_SOCIAL", ("social network", "community app", "creator network", "social app", "feed", "friends", "consumer app", "gen z", "young professionals")),
    ("B2B_SAAS", ("saas", "b2b software", "enterprise software", "workflow software", "api platform", "software", "procurement", "approval workflow", "dashboard", "subscription software",
                    "bookkeeping", "accounting", "reconciliation", "tally", "erp", "crm", "per month", "smes", "automation")),
)


ICP_MARKETS = (
    ("Lucknow", "Uttar Pradesh"), ("Coimbatore", "Tamil Nadu"), ("Guwahati", "Assam"), ("Kochi", "Kerala"),
    ("Indore", "Madhya Pradesh"), ("Ranchi", "Jharkhand"), ("Bengaluru", "Karnataka"), ("Surat", "Gujarat"),
    ("Jaipur", "Rajasthan"), ("Patna", "Bihar"), ("Mumbai", "Maharashtra"), ("Bhubaneswar", "Odisha"),
    ("Hyderabad", "Telangana"), ("Pune", "Maharashtra"), ("Chandigarh", "Punjab"), ("Visakhapatnam", "Andhra Pradesh"),
    ("Delhi NCR", "Delhi"), ("Mysuru", "Karnataka"), ("Nagpur", "Maharashtra"), ("Siliguri", "West Bengal"),
)


PERSONA_TIERS = ("VALUE_CONSTRAINED", "MASS_MARKET", "ASPIRATIONAL", "AFFLUENT", "ENTERPRISE_BUDGET")


OBJECTOR_SENTIMENTS = {"CYNICAL", "SKEPTICAL", "NEGATIVE"}


OPEN_SENTIMENTS = {"POSITIVE", "NEUTRAL"}


ALL_SENTIMENTS = OBJECTOR_SENTIMENTS | OPEN_SENTIMENTS


# Ten buyer personality types. Every segment gets one person of each type, so
# the 50-person panel differs by both situation (segment) and temperament.
# lean: objector -> must be CYNICAL/SKEPTICAL/NEGATIVE, open -> POSITIVE/NEUTRAL,
# either -> the model decides from the facts.
PERSONALITY_TYPES = (
    ("price_hawk", "Price hawk", "Compares every rupee against the current option and counts hidden fees.", "objector"),
    ("habit_loyalist", "Habit loyalist", "Sticks with what already works and distrusts change for its own sake.", "objector"),
    ("risk_avoider", "Risk avoider", "Worries about what breaks, who is liable, and how to undo the switch.", "objector"),
    ("evidence_skeptic", "Evidence skeptic", "Wants numbers, references, or a trial before believing any claim.", "objector"),
    ("trust_guardian", "Trust guardian", "Cares about privacy, safety, and whether the company will still exist next year.", "objector"),
    ("early_tinkerer", "Early tinkerer", "Enjoys trying new things first and forgives rough edges if the idea is right.", "open"),
    ("convenience_maximiser", "Convenience maximiser", "Pays for anything that removes effort or waiting from the routine.", "open"),
    ("status_seeker", "Status seeker", "Adopts what feels premium, modern, or worth showing to peers.", "open"),
    ("time_starved", "Time-starved juggler", "Has no time to learn a new tool; judges it in the first two minutes.", "either"),
    ("community_connector", "Community connector", "Decides with friends, family, or a peer group and spreads the word either way.", "either"),
)


PANEL_GIVEN_NAMES = (
    "Aarushi", "Bimal", "Charu", "Danish", "Esha", "Firoz", "Gauri", "Hemant", "Ira", "Javed",
    "Kavya", "Lobsang", "Meenal", "Naveen", "Oindrila", "Prakash", "Qamar", "Ritu", "Sanjay", "Tenzin",
    "Usha", "Varun", "Wafa", "Yamini", "Zubin", "Abhay", "Bhavna", "Chetan", "Deepa", "Eshan",
    "Fatima", "Gopal", "Harini", "Imran", "Jaya", "Kunal", "Lata", "Mohit", "Nisha", "Omkar",
    "Pallavi", "Rahul", "Shreya", "Tarun", "Uma", "Vivek", "Anjali", "Siddharth", "Rekha", "Aditya",
)


PANEL_SURNAMES = (
    "Agarwal", "Bora", "Chakraborty", "D'Souza", "Ekka", "Faruqi", "Gogoi", "Hegde", "Irani", "Jaiswal",
    "Koul", "Lal", "Munda", "Nair", "Oza", "Pillai", "Qureshi", "Reddy", "Sangma", "Tamang",
    "Uppal", "Varma", "Wadia", "Yadav", "Zaidi", "Ahluwalia", "Bhatt", "Chauhan", "Deshmukh", "Fernandes",
    "Ganguly", "Hussain", "Iyengar", "Joshi", "Kulkarni", "Lepcha", "Mehra", "Naidu", "Ojha", "Pandey",
    "Rao", "Saxena", "Thakur", "Upadhyay", "Vaidya", "Walia", "Bhowmik", "Kapoor", "Menon", "Sethi",
)


CITY_ALIASES = {"bangalore": "Bengaluru", "gurgaon": "Delhi NCR", "gurugram": "Delhi NCR", "noida": "Delhi NCR",
                "delhi": "Delhi NCR", "bombay": "Mumbai", "vizag": "Visakhapatnam"}
# Cities recognised in a brief beyond ICP_MARKETS (kept separate so the legacy ICP pool is unchanged).
EXTRA_BRIEF_CITIES = (
    ("Nashik", "Maharashtra"), ("Ahmedabad", "Gujarat"), ("Chennai", "Tamil Nadu"), ("Kolkata", "West Bengal"),
    ("Vadodara", "Gujarat"), ("Rajkot", "Gujarat"), ("Ludhiana", "Punjab"), ("Bhopal", "Madhya Pradesh"),
    ("Kanpur", "Uttar Pradesh"), ("Varanasi", "Uttar Pradesh"), ("Madurai", "Tamil Nadu"), ("Aurangabad", "Maharashtra"),
    ("Dehradun", "Uttarakhand"), ("Raipur", "Chhattisgarh"), ("Thiruvananthapuram", "Kerala"), ("Mangaluru", "Karnataka"),
)


PANEL_SOURCE = "Simulated buyer (segment from the brief x personality type). Assumption until verified in real interviews."




TIER_ALTERNATIVE_TYPE = {
    TIER_MNC: "GLOBAL_INCUMBENT",
    TIER_TRAD: "UNORGANISED_ALTERNATIVE",
    TIER_HABIT: "LOCAL_WORKFLOW",
    TIER_STARTUP: "INDIAN_STARTUP",
}


MAX_SELF_HEALING_ATTEMPTS = 3


# --- Board (Stage 3) ---------------------------------------------------------
BOARD_PILLARS = ("Commercial Viability", "Customer Desirability", "Operational Feasibility")
BRANCHES_PER_PILLAR = 2
# The five facts Pass 1 pulls out of a pitch.
MECHANIC_FIELDS = ("core_value_prop", "target_buyer", "acquisition_channel", "monetization_mechanism", "primary_operational_bottleneck")
# One separate question per branch, so no two branches can be about the same issue. Order = board order.
# key: (pillar, the pitch fact it rests on, the question, words that tie a panel objection to it)
ISSUE_AREAS: dict[str, tuple[str, str, str, tuple[str, ...]]] = {
    "price": ("Commercial Viability", "monetization_mechanism", "Will this buyer pay this price, and is enough left after costs?",
              ("price", "cost", "costly", "expensive", "fee", "pay", "paying", "budget", "afford", "rs", "money", "charge", "discount", "cheap")),
    "reaching_buyers": ("Commercial Viability", "acquisition_channel", "Will the planned sales channel bring enough buyers?",
                        ("heard", "find", "referral", "recommend", "ad", "ads", "agent", "consultant", "dealer", "instagram", "whatsapp", "visit")),
    "switching": ("Customer Desirability", "core_value_prop", "Will buyers leave what they use today? (habit, effort to change, taste, fit)",
                  ("current", "already", "workaround", "habit", "switch", "change", "learn", "excel", "register", "disrupt", "existing", "time", "taste", "easy", "complicated")),
    "trust": ("Customer Desirability", "target_buyer", "Will buyers believe it works and feel safe? (proof, privacy, quality, refunds)",
              ("trust", "proof", "privacy", "private", "data", "safe", "safety", "secure", "security", "fake", "genuine", "quality", "guarantee", "refund", "liability", "wrong", "hygiene", "fraud")),
    "daily_delivery": ("Operational Feasibility", "primary_operational_bottleneck", "Can the team do the work well every day as orders grow? (staff, time, supply, repairs)",
                       ("late", "delay", "slow", "support", "staff", "delivery", "reliable", "downtime", "break", "error", "errors", "mistake", "stock", "setup", "training")),
    "rules_and_cash": ("Operational Feasibility", "primary_operational_bottleneck", "What law, licence, tax or cash gap could stop the business?",
                       ("law", "legal", "licence", "license", "tax", "gst", "pf", "penalty", "compliance", "audit", "rules", "credit", "insurance")),
}
NODE_TITLE_MAX_WORDS = 8  # the prompt asks for 7; one spare word beats a title cut in half
NODE_TITLE_MAX_CHARS = 56  # fits the canvas card: 19 characters x 3 lines

# --- De-duplication (engines/dedup.py) -----------------------------------------
# Cosine similarity on MiniLM sentence embeddings. Objections from the panel merge into
# one cluster at a lower bar than two board nodes, which must be clearly the same claim.
OBJECTION_MERGE_SIMILARITY = 0.72
NODE_DUPLICATE_SIMILARITY = 0.84
# Token-overlap (Jaccard) fallback when the embedding model is unavailable.
OBJECTION_MERGE_JACCARD = 0.5
NODE_DUPLICATE_JACCARD = 0.6
STEP_DUPLICATE_SIMILARITY = 0.88
STEP_DUPLICATE_JACCARD = 0.7

# --- Playbook (Stage 4) ---------------------------------------------------------
PLAYBOOK_MAX_ATTEMPTS = 3  # first try + 2 repair retries, then HTTP 502
PLAYBOOK_RISK_NODES = 5  # top weighted frictions the playbook must address
