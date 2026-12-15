"""Static tables the stages read: domain rules and keywords, numeric benchmarks, panel name pools, retry limits."""
from engines.competitor_pool import HABIT as TIER_HABIT, MNC as TIER_MNC, STARTUP as TIER_STARTUP, TRAD as TIER_TRAD


DOMAIN_RULES: dict[str, dict] = {
    "QUICK_COMMERCE": {
        "customer_mode": "B2C", "business_model": "hyperlocal on-demand fulfilment", "unit_economic_law": "Order contribution must cover picker time, rider utilisation, dark-store fixed cost, refunds, and shrinkage.", "primary_constraint": "Dark-store density and rider utilisation determine whether speed creates margin or burns cash.",
        "friction_lenses": ["dark-store density", "picker throughput", "rider utilisation", "inventory accuracy", "basket contribution"], "metric_lenses": ["minutes from order to door", "items picked per labour hour", "rider orders per hour", "stock-out substitution rate", "contribution per order", "repeat order rate"], "competitor_lenses": ["quick-commerce networks", "neighbourhood kirana delivery", "food-delivery logistics"], "forbidden_mechanics": ["marketplace liquidity", "generic catalogue conversion"],
        "competitors": (("Zepto", 91), ("Blinkit", 94), ("Swiggy Instamart", 89), ("BigBasket Now", 78)),
        "blueprint": (("Dark Store Contribution", "Positive Basket Contribution", "Subsidy Dependent Orders"), ("Rider Utilisation Discipline", "Dense Delivery Batches", "Idle Rider Minutes"), ("Instant Need Reliability", "Accurate Item Promise", "Stockout Substitution Anger"), ("Habit Formation Timing", "Repeat Emergency Orders", "Delivery Fee Resistance"), ("Picker Throughput Control", "Fast Shelf Retrieval", "Mis Pick Refund Spiral"), ("Local Supply Resilience", "Reliable Replenishment Windows", "Night Shift Shrinkage")),
    },
    "B2B_SAAS": {
        "customer_mode": "B2B", "business_model": "recurring software workflow", "unit_economic_law": "Gross retention, expansion, CAC payback, and implementation cost decide whether subscriptions compound.", "primary_constraint": "A buyer must reach recurring workflow value before procurement, integration, and change fatigue stall adoption.",
        "friction_lenses": ["CAC payback", "gross retention", "implementation time", "seat activation", "procurement friction"], "metric_lenses": ["12-month CAC payback", "net revenue retention", "time to first value", "weekly active seats", "logo churn", "expansion rate"], "competitor_lenses": ["incumbent SaaS suites", "internal workflows", "budget-owner alternatives"], "forbidden_mechanics": ["dark-store throughput", "marketplace liquidity"],
        "competitors": (("Zoho", 89), ("Freshworks", 86), ("Keka", 74), ("Darwinbox", 82)),
        "blueprint": (("CAC Payback Discipline", "Recoverable Acquisition Spend", "Long Payback Runway"), ("Retention Margin Integrity", "Repeat Account Expansion", "Silent Seat Churn"), ("Operator Value Timing", "Fast First Workflow", "Spreadsheet Reversion"), ("Budget Owner Proof", "Visible Cost Avoidance", "Procurement Discount Pressure"), ("Implementation Ownership", "Reliable System Integration", "Security Review Stall"), ("Support Capacity Discipline", "Repeatable Account Setup", "Founder Escalation Load")),
    },
    "MARKETPLACE": {
        "customer_mode": "MULTI_SIDED", "business_model": "two-sided demand and supply network", "unit_economic_law": "Liquidity, fill rate, take rate, and trust must improve on both sides before network effects are real.", "primary_constraint": "Supply quality and demand density must meet in the same local or vertical market at the same time.",
        "friction_lenses": ["supply liquidity", "demand density", "match quality", "take rate", "trust and dispute resolution"], "metric_lenses": ["fill rate", "time to match", "active supply rate", "repeat demand rate", "take rate", "dispute resolution time"], "competitor_lenses": ["category marketplaces", "offline brokers", "direct bilateral trade"], "forbidden_mechanics": ["single-sided SaaS retention", "dark-store picker throughput"],
        "competitors": (("Urban Company", 86), ("Meesho", 87), ("IndiaMART", 83), ("Udaan", 79)),
        "blueprint": (("Take Rate Integrity", "Positive Match Contribution", "Subsidised Match Dependence"), ("Supply Density Control", "Reliable Active Supply", "Provider No Show"), ("Demand Trust Formation", "High Intent Match Requests", "Off Platform Bargaining"), ("Two Sided Liquidity", "Fast Qualified Matching", "Empty Search Results"), ("Quality Verification Control", "Predictable Service Standard", "First Transaction Dispute"), ("Dispute Recovery Speed", "Trusted Resolution Outcome", "Broker Relationship Override")),
    },
    "HARDWARE_CAPEX": {
        "customer_mode": "B2B", "business_model": "capital equipment deployment", "unit_economic_law": "BOM cost, yield, installation time, warranty exposure, and working capital determine deployment viability.", "primary_constraint": "A technical promise is worthless if manufacturing, field installation, or servicing fails at scale.",
        "friction_lenses": ["BOM cost", "yield", "supply chain lead time", "installation cycle", "warranty exposure"], "metric_lenses": ["BOM variance", "production yield", "installation lead time", "field failure rate", "warranty cost", "working-capital days"], "competitor_lenses": ["incumbent equipment vendors", "manual equipment workflows", "import alternatives"], "forbidden_mechanics": ["DAU MAU", "social viral loops"],
        "competitors": (("Ather Energy", 80), ("Ola Electric", 82), ("Tata Technologies", 78), ("Amber Enterprises", 74)),
        "blueprint": (("BOM Margin Discipline", "Repeatable Unit Contribution", "Component Cost Shock"), ("Capital Recovery Control", "Funded Deployment Cycles", "Inventory Cash Lockup"), ("Buyer Proof Threshold", "Measured Field Reliability", "Reference Site Failure"), ("Installation Trust", "Low Downtime Commissioning", "Operator Training Refusal"), ("Supply Chain Resilience", "Qualified Component Yield", "Single Supplier Delay"), ("Warranty Exposure Control", "Fast Field Repair", "Service Part Stockout")),
    },
    "DEEPTECH": {
        "customer_mode": "B2B", "business_model": "technical moat and long validation cycle", "unit_economic_law": "Technical performance, validation time, certification, and expensive deployment cycles determine survivability.", "primary_constraint": "The science must cross a buyer's validation and procurement threshold before capital runs out.",
        "friction_lenses": ["technical validation", "certification", "pilot cycle time", "procurement proof", "specialist talent"], "metric_lenses": ["validated performance delta", "pilot conversion time", "certification milestone", "deployment uptime", "technical support hours", "cash months per validation cycle"], "competitor_lenses": ["incumbent industrial systems", "research substitutes", "in-house engineering"], "forbidden_mechanics": ["instant consumer conversion", "generic CAC growth"],
        "competitors": (("Agnikul Cosmos", 75), ("Bellatrix Aerospace", 76), ("Detect Technologies", 78), ("Skyroot Aerospace", 80)),
        "blueprint": (("Validation Capital Discipline", "Buyer Verified Performance", "Lab Only Evidence"), ("Deployment Margin Control", "Repeatable Pilot Economics", "Custom Engineering Drain"), ("Technical Trust Threshold", "Reference Grade Results", "Procurement Proof Gap"), ("Adoption Cycle Patience", "Committed Design Partners", "Pilot Limbo Drift"), ("Certification Path Control", "Defined Compliance Milestones", "Regulatory Test Failure"), ("Specialist Delivery Capacity", "Reliable Field Commissioning", "Expert Bottleneck")),
    },
    "CONSUMER_SOCIAL": {
        "customer_mode": "B2C", "business_model": "consumer network and habit product", "unit_economic_law": "Retention, content or connection density, and organic referral must outrun paid acquisition.", "primary_constraint": "A user must encounter social value before novelty decays and the feed becomes empty.",
        "friction_lenses": ["Day-7 retention", "DAU MAU", "content density", "invitation loop", "trust and safety"], "metric_lenses": ["Day-7 retention", "DAU MAU", "weekly creator supply", "invites per active user", "feed session completion", "moderation response time"], "competitor_lenses": ["social networks", "creator platforms", "offline communities"], "forbidden_mechanics": ["enterprise procurement", "BOM supply chain"],
        "competitors": (("ShareChat", 80), ("Moj", 75), ("Koo", 60), ("Josh", 72)),
        "blueprint": (("Habit Loop Economics", "Repeat Weekly Sessions", "Paid Acquisition Churn"), ("Organic Growth Control", "Invites Per Active User", "Referral Incentive Abuse"), ("First Feed Value", "Immediate Social Relevance", "Empty Feed Exit"), ("Trust Formation Speed", "Safe Peer Interaction", "Spam Group Invasion"), ("Creator Supply Reliability", "Consistent Fresh Content", "Creator Posting Fatigue"), ("Safety Operations Control", "Fast Abuse Resolution", "Moderation Backlog")),
    },
    "HYPERLOCAL_LOGISTICS": {
        "customer_mode": "B2B", "business_model": "last-mile logistics and fleet operations", "unit_economic_law": "Trip contribution, route density, driver utilisation, and cash reconciliation set the cost floor.", "primary_constraint": "The network must retain drivers and complete dense routes without exceptions swallowing dispatch capacity.",
        "friction_lenses": ["route density", "driver utilisation", "fuel cost", "proof of delivery", "cash settlement"], "metric_lenses": ["orders per route", "driver hours per completed stop", "cost per drop", "first-attempt success", "cash variance", "proof-of-delivery disputes"], "competitor_lenses": ["logistics networks", "fleet aggregators", "phone-based dispatch"], "forbidden_mechanics": ["marketplace take rate", "consumer social DAU"],
        "competitors": (("Porter", 82), ("Delhivery", 88), ("Shadowfax", 78), ("BlackBuck", 78)),
        "blueprint": (("Trip Contribution Integrity", "Profitable Dense Routes", "Empty Return Miles"), ("Driver Utilisation Control", "Reliable Completed Stops", "Idle Driver Hours"), ("Dispatcher Trust Proof", "Live Exception Visibility", "Phone Call Dispatch Habit"), ("Payout Confidence", "Accurate Trip Settlement", "Cash Settlement Dispute"), ("Fleet Adoption Control", "Driver Workflow Compliance", "Driver App Abandonment"), ("Proof Of Delivery", "Verified Completion Evidence", "Recipient Signature Dispute")),
    },
    "D2C_BRAND": {
        "customer_mode": "B2C", "business_model": "direct consumer brand", "unit_economic_law": "Contribution margin, repeat rate, CAC payback, returns, and inventory turns determine whether brand demand compounds.", "primary_constraint": "The product must earn repeat purchase before discounting and returns consume gross margin.",
        "friction_lenses": ["gross margin", "repeat purchase", "CAC payback", "return rate", "inventory turns"], "metric_lenses": ["contribution after marketing", "60-day repeat rate", "CAC payback", "return-to-origin rate", "inventory turns", "refund rate"], "competitor_lenses": ["D2C brands", "marketplace sellers", "offline retail"], "forbidden_mechanics": ["two-sided liquidity", "BOM certification"],
        "competitors": (("Mamaearth", 82), ("boAt", 84), ("Wakefit", 76), ("Nykaa", 88)),
        "blueprint": (("Contribution Margin Integrity", "Profitable First Order", "Discount Coupon Erosion"), ("Repeat Purchase Economics", "Healthy Cohort Reorder", "Return To Origin Spike"), ("Product Trust Trigger", "Clear First Use Value", "Marketplace Price Comparison"), ("Brand Recall Formation", "Peer Recommendation Pull", "Free Alternative Habit"), ("Inventory Turn Control", "Reliable Stock Availability", "Forecasting Overstock"), ("Fulfilment Recovery Speed", "Fast Refund Resolution", "Courier Pickup Failure")),
    },
    "FINTECH": {
        "customer_mode": "B2B", "business_model": "regulated financial workflow", "unit_economic_law": "Trust, compliance cost, loss exposure, collection quality, and cost to serve determine margin.", "primary_constraint": "Regulatory and credit risk can erase apparent distribution progress overnight.",
        "friction_lenses": ["credit loss", "compliance", "collection quality", "fraud", "trust"], "metric_lenses": ["delinquency rate", "collection efficiency", "fraud loss", "cost per verified account", "time to settlement", "compliance exception rate"], "competitor_lenses": ["financial platforms", "banks", "manual ledger workflows"], "forbidden_mechanics": ["fashion conversion", "feed engagement"],
        "competitors": (("PhonePe", 92), ("Paytm", 88), ("Khatabook", 82), ("Pine Labs", 79)),
        "blueprint": (("Credit Loss Discipline", "Healthy Collection Quality", "Working Capital Default Exposure"), ("Compliance Cost Control", "Low Cost Verification", "KYC Exception Backlog"), ("Trust Trigger Design", "Verified Transaction Confidence", "Cash Ledger Habit"), ("Settlement Reliability", "Predictable Money Movement", "WhatsApp Proof Demand"), ("Field Collection Control", "Accurate Agent Reconciliation", "FOS Receipt Leakage"), ("Fraud Recovery Speed", "Fast Exception Containment", "Synthetic Account Abuse")),
    },
    "HEALTHTECH": {
        "customer_mode": "B2B", "business_model": "care delivery workflow", "unit_economic_law": "Staff time, care quality, patient retention, compliance, and reimbursement determine viability.", "primary_constraint": "A clinical workflow must reduce risk and delay without adding another front-desk burden.",
        "friction_lenses": ["care quality", "staff workflow", "patient trust", "data privacy", "no-show rate"], "metric_lenses": ["care turnaround time", "no-show rate", "staff minutes per patient", "follow-up completion", "record accuracy", "patient retention"], "competitor_lenses": ["health platforms", "hospital systems", "paper and WhatsApp workflows"], "forbidden_mechanics": ["generic marketplace liquidity", "dark-store density"],
        "competitors": (("Practo", 80), ("MediBuddy", 76), ("Eka Care", 70), ("Tata 1mg", 86)),
        "blueprint": (("Clinic Revenue Integrity", "Paid Appointment Recovery", "No Show Revenue Loss"), ("Staff Time Economics", "Lower Front Desk Load", "Manual Billing Rework"), ("Patient Trust Trigger", "Faster Care Clarity", "Doctor Advice WhatsApp"), ("Care Continuity Proof", "Follow Up Compliance", "Family Decision Delay"), ("Clinic Workflow Control", "Reliable Staff Handoffs", "Reception Queue Breakdown"), ("Record Exception Recovery", "Accurate Patient Context", "Prescription Data Mismatch")),
    },
    "EDTECH": {
        "customer_mode": "B2C", "business_model": "learning outcome and parent-funded adoption", "unit_economic_law": "Learning retention, payment completion, cohort engagement, and instructor efficiency determine durable demand.", "primary_constraint": "Parents and learners need proof of outcomes before free content and tuition substitutes win.",
        "friction_lenses": ["learning retention", "parent trust", "fee collection", "teacher workload", "free substitution"], "metric_lenses": ["lesson completion", "weekly learner retention", "parent renewal", "paid conversion", "teacher minutes per learner", "refund rate"], "competitor_lenses": ["edtech platforms", "tuition centres", "free content"], "forbidden_mechanics": ["enterprise seat expansion", "hardware BOM"],
        "competitors": (("Physics Wallah", 86), ("Unacademy", 82), ("Teachmint", 74), ("Classplus", 72)),
        "blueprint": (("Fee Collection Integrity", "Paid Cohort Commitment", "Parent Payment Delay"), ("Teacher Time Economics", "Repeat Lesson Completion", "Tutor Admin Overload"), ("Parent Trust Trigger", "Visible Learning Progress", "WhatsApp Homework Habit"), ("Student Retention Proof", "Weekly Learning Momentum", "Free Video Substitution"), ("Classroom Adoption Control", "Teacher Workflow Fit", "Teacher Tool Resistance"), ("Attendance Exception Recovery", "Reliable Parent Alerts", "Last Minute Schedule Changes")),
    },
    "GENERAL_BUSINESS": {
        "customer_mode": "B2B", "business_model": "validated operating business", "unit_economic_law": "A repeatable buyer problem must cover acquisition, delivery, and support before growth creates value.", "primary_constraint": "The founding team must find a concrete recurring workflow rather than sell a broad promise.",
        "friction_lenses": ["buyer urgency", "delivery cost", "repeat usage", "channel access", "support capacity"], "metric_lenses": ["paid pilot conversion", "time to first outcome", "cost to serve", "repeat workflow completion", "referral rate", "support minutes"], "competitor_lenses": ["local operating alternatives", "incumbent software", "manual coordination"], "forbidden_mechanics": ["generic ecommerce rules", "generic social metrics"],
        "competitors": (("Zoho", 89), ("Tally Solutions", 88), ("Khatabook", 82), ("Razorpay", 83)),
        "blueprint": (("Owner Margin Integrity", "Paid Workflow Renewal", "Discount Led Churn"), ("Service Cost Control", "Positive Contribution Proof", "Custom Setup Creep"), ("Daily Urgency Trigger", "Visible Rework Reduction", "WhatsApp Status Quo"), ("Switching Proof Threshold", "Faster Decision Outcome", "Owner Change Fatigue"), ("Channel Execution Control", "Repeatable Field Adoption", "Agent Followup Failure"), ("Exception Recovery Discipline", "Reliable Issue Resolution", "Founder Support Overload")),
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


DOMAIN_NUMERIC_BENCHMARKS: dict[str, tuple[str, ...]] = {
    "QUICK_COMMERCE": (
        "< 12 minutes at the 90th percentile", ">= 70 items per labour-hour", ">= 2.5 orders per rider-hour",
        "< 5% of order lines substituted", "> ₹15 contribution per completed order", ">= 35% repeat purchase within 30 days",
    ),
    "B2B_SAAS": (
        "< 9 months fully loaded CAC payback", ">= 110% net revenue retention", "< 14 days to first completed workflow",
        ">= 60% of purchased seats active weekly", "< 2% monthly logo churn", ">= 15% annual account expansion",
    ),
    "MARKETPLACE": (
        ">= 70% qualified-request fill rate", "< 30 minutes median time to match", ">= 60% of verified supply active monthly",
        ">= 35% demand-side repeat rate", ">= 12% realised take rate", "< 24 hours to close a dispute",
    ),
    "HARDWARE_CAPEX": (
        "< 5% BOM variance from quote", ">= 92% first-pass production yield", "< 7 days from site readiness to commissioning",
        "< 2% field failures in the first 90 days", "< 4% of revenue spent on warranty", "< 90 working-capital days",
    ),
    "DEEPTECH": (
        ">= 20% independently measured performance delta", "< 120 days from pilot start to contract decision", ">= 1 certification milestone per quarter",
        ">= 99% deployment uptime", "< 8 specialist-support hours per site per week", ">= 18 months of cash per validation cycle",
    ),
    "CONSUMER_SOCIAL": (
        ">= 35% Day-7 retention", ">= 35% DAU/MAU", ">= 3 weekly posts per retained creator",
        ">= 0.4 invitations per active user", ">= 65% feed-session completion", "< 30 minutes median moderation response",
    ),
    "HYPERLOCAL_LOGISTICS": (
        ">= 18 completed orders per route", "< 0.35 driver-hours per completed stop", "< ₹45 direct cost per drop",
        ">= 95% first-attempt delivery success", "< 0.5% cash-settlement variance", "< 1% proof-of-delivery disputes",
    ),
    "D2C_BRAND": (
        "> ₹150 contribution after marketing per first order", ">= 28% repeat purchase within 60 days", "< 90 days CAC payback",
        "< 8% return-to-origin rate", ">= 4 inventory turns per year", "< 4% refund rate",
    ),
    "FINTECH": (
        "< 3% delinquency in the target cohort", ">= 96% collection efficiency", "< 0.25% fraud loss as a share of GMV",
        "< ₹120 cost per verified account", "settlement completed by T+1", "< 1% compliance-exception rate",
    ),
    "HEALTHTECH": (
        "< 20 minutes clinical turnaround for the target hand-off", "< 10% no-show rate", "< 7 staff minutes per patient",
        ">= 70% follow-up completion", ">= 99% record accuracy", ">= 65% returning-patient retention",
    ),
    "EDTECH": (
        ">= 70% lesson completion", ">= 55% weekly learner retention", ">= 60% parent renewal",
        ">= 12% paid conversion from qualified learners", "< 8 teacher minutes per learner per week", "< 5% refund rate",
    ),
    "GENERAL_BUSINESS": (
        ">= 15% paid-pilot conversion", "< 7 days to first useful outcome", "< 40% of contract value spent on delivery",
        ">= 2 repeat workflow completions per account per week", ">= 20% referral rate", "< 15 support minutes per delivered outcome",
    ),
}


DOMAIN_OPERATIONAL_CONTEXT = {
    "QUICK_COMMERCE": "dark-store, picker, and rider loop",
    "B2B_SAAS": "buyer onboarding, workflow adoption, and renewal loop",
    "MARKETPLACE": "supply-demand matching and dispute loop",
    "HARDWARE_CAPEX": "BOM, factory, installation, and warranty loop",
    "DEEPTECH": "technical validation, pilot, and procurement loop",
    "CONSUMER_SOCIAL": "first-session, creator-supply, and moderation loop",
    "HYPERLOCAL_LOGISTICS": "dispatch, driver, proof-of-delivery, and settlement loop",
    "D2C_BRAND": "product trial, reorder, fulfilment, and returns loop",
    "FINTECH": "verification, collection, settlement, and loss-control loop",
    "HEALTHTECH": "care hand-off, staff workflow, and follow-up loop",
    "EDTECH": "lesson, parent-proof, and learner-retention loop",
    "GENERAL_BUSINESS": "buyer delivery, repeat-use, and support loop",
}


TACTIC_EVIDENCE_GATES = (
    "three consecutive clean cycles", "two audited shifts", "five completed buyer workflows", "a 30-order operating sample",
    "one full weekly cohort", "a signed incident postmortem", "four straight days inside target", "a 20-case exception sample",
    "two buyer renewals", "a verified field-installation batch", "a 14-day retention window", "a 50-transaction ledger",
    "one procurement committee review", "a seven-day quality run", "a second supplier check", "a 90-day failure cohort",
    "a 25-user activation sample", "a 10-route dispatch sample", "three paid account expansions", "a 48-hour dispute log",
    "a 40-session learning cohort", "a 15-site deployment sample", "two cash-collection cycles", "a weekly executive review",
)


TIER_ALTERNATIVE_TYPE = {
    TIER_MNC: "GLOBAL_INCUMBENT",
    TIER_TRAD: "UNORGANISED_ALTERNATIVE",
    TIER_HABIT: "LOCAL_WORKFLOW",
    TIER_STARTUP: "INDIAN_STARTUP",
}


MAX_SELF_HEALING_ATTEMPTS = 3
