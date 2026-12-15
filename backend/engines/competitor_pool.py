"""India competitor pool for Prudex's competitor-foresight stage.

Every sector carries four tiers so a board never collapses into a
startup-only view:

* MNC_INCUMBENT        – listed companies, conglomerates, banks, cooperatives
                         and global players already operating in India.
* TRADITIONAL_BUSINESS – established "boring" businesses: kiranas, dealers,
                         distributors, CA firms, moneylenders, tuition centres.
* LOCAL_HABIT          – unorganised behaviour the buyer already relies on
                         (Excel, WhatsApp, cash credit, doing it yourself).
* STARTUP              – venture-backed / new-economy companies (one lane only).

`strength` is a Prudex estimate (0-100) of brand, distribution and buyer
trust in India.  It is a planning heuristic, not a sourced market figure.
`keywords` are matched as whole words against the five brief fields to
choose the most relevant entries for each tier.
"""

from __future__ import annotations

MNC = "MNC_INCUMBENT"
TRAD = "TRADITIONAL_BUSINESS"
HABIT = "LOCAL_HABIT"
STARTUP = "STARTUP"
TIERS = (MNC, TRAD, HABIT, STARTUP)

# (name, tier, what it actually does, strength, keywords)
Entry = tuple[str, str, str, int, tuple[str, ...]]

# Sector metadata.  `domain` is the economic-physics domain the rest of the
# pipeline (friction graph, playbook, ICPs) uses for this sector.
SECTOR_META: dict[str, dict] = {
    "QUICK_COMMERCE": {"label": "Quick commerce and grocery delivery", "domain": "QUICK_COMMERCE", "density": 70, "durability": 42,
        "durability_note": "Speed alone is copied quickly; durable players own dense supply, private labels, or a loyal neighbourhood base."},
    "B2B_SAAS": {"label": "Business software", "domain": "B2B_SAAS", "density": 66, "durability": 60,
        "durability_note": "Software lasts when it becomes the system of record a business cannot switch off without pain."},
    "MARKETPLACE": {"label": "Marketplaces and brokerage", "domain": "MARKETPLACE", "density": 64, "durability": 55,
        "durability_note": "A marketplace lasts only after one side cannot find the other as reliably anywhere else."},
    "HARDWARE_CAPEX": {"label": "Equipment and hardware", "domain": "HARDWARE_CAPEX", "density": 48, "durability": 62,
        "durability_note": "Hardware businesses last through service networks, spares and installed base, not the first sale."},
    "DEEPTECH": {"label": "Deep technology", "domain": "DEEPTECH", "density": 38, "durability": 58,
        "durability_note": "Deep tech lasts when certified performance and long buyer contracts outrun the cash burn."},
    "CONSUMER_SOCIAL": {"label": "Consumer apps and communities", "domain": "CONSUMER_SOCIAL", "density": 72, "durability": 30,
        "durability_note": "Consumer apps are fragile: attention moves fast and global platforms set the bar for free."},
    "HYPERLOCAL_LOGISTICS": {"label": "Logistics and delivery", "domain": "HYPERLOCAL_LOGISTICS", "density": 66, "durability": 55,
        "durability_note": "Logistics lasts through route density, contracts with steady shippers and tight cash control."},
    "D2C_BRAND": {"label": "Consumer brands", "domain": "D2C_BRAND", "density": 74, "durability": 50,
        "durability_note": "Brands last when repeat buyers and offline distribution carry them after paid ads get expensive."},
    "FINTECH": {"label": "Finance, credit and payments", "domain": "FINTECH", "density": 72, "durability": 58,
        "durability_note": "Finance businesses last on low losses, regulatory standing and cheap capital, not on user counts."},
    "HEALTHTECH": {"label": "Healthcare", "domain": "HEALTHTECH", "density": 62, "durability": 66,
        "durability_note": "Healthcare demand is steady; trust, licences and doctor relationships make a business durable."},
    "EDTECH": {"label": "Education and coaching", "domain": "EDTECH", "density": 70, "durability": 56,
        "durability_note": "Education lasts on results parents can see and word of mouth, not on content volume."},
    "GENERAL_BUSINESS": {"label": "General business", "domain": "GENERAL_BUSINESS", "density": 55, "durability": 55,
        "durability_note": "A business lasts when a repeat buyer problem covers delivery and support costs month after month."},
    # Traditional sectors added so non-startup briefs are not forced into tech buckets.
    "AGRI_DAIRY": {"label": "Agriculture, dairy and farm inputs", "domain": "GENERAL_BUSINESS", "density": 58, "durability": 76,
        "customer_mode": "B2B", "business_model": "farm input and dairy supply business",
        "unit_economic_law": "Input cost, seasonal prices, credit to farmers and transport per village set the margin.",
        "primary_constraint": "Farmers buy on trust, credit and proven yield; cooperatives and village dealers already hold that trust.",
        "competitor_lenses": ["cooperatives", "village dealers", "branded agri companies"],
        "durability_note": "Food and farm demand never disappears; durable players own procurement relationships and quality consistency."},
    "FOOD_SERVICE": {"label": "Food service, restaurants and tiffin", "domain": "GENERAL_BUSINESS", "density": 76, "durability": 58,
        "customer_mode": "B2C", "business_model": "food service and meal business",
        "unit_economic_law": "Food cost, wastage, rent, staff and delivery commission must leave margin on every meal.",
        "primary_constraint": "Taste consistency and repeat customers decide survival long before branding does.",
        "competitor_lenses": ["restaurant chains", "home cooks and messes", "food delivery platforms"],
        "durability_note": "Daily meals are a necessity; durable food businesses win on consistency, hygiene and a loyal local base."},
    "RETAIL_TRADING": {"label": "Retail, wholesale and trading", "domain": "GENERAL_BUSINESS", "density": 78, "durability": 64,
        "customer_mode": "B2C", "business_model": "retail and trading business",
        "unit_economic_law": "Gross margin, stock turns, rent and supplier credit decide cash flow.",
        "primary_constraint": "Working capital tied in stock and credit to customers can sink a profitable-looking shop.",
        "competitor_lenses": ["modern retail chains", "kiranas and dealers", "online marketplaces"],
        "durability_note": "Retail lasts on location, supplier terms and repeat customers; thin margins punish poor stock control."},
    "MANUFACTURING": {"label": "Manufacturing and industrial supply", "domain": "HARDWARE_CAPEX", "density": 56, "durability": 70,
        "customer_mode": "B2B", "business_model": "manufacturing and industrial supply business",
        "unit_economic_law": "Raw material cost, capacity use, rejection rate and receivable days decide margin.",
        "primary_constraint": "Buyers demand consistent quality and long credit periods before giving repeat orders.",
        "competitor_lenses": ["large manufacturers", "MSME job-work units", "imports"],
        "durability_note": "Manufacturing lasts through repeat buyer contracts, quality certifications and efficient capacity use."},
    "BUILDING_MATERIALS": {"label": "Construction and building materials", "domain": "GENERAL_BUSINESS", "density": 70, "durability": 74,
        "customer_mode": "B2B", "business_model": "construction and building materials trade",
        "unit_economic_law": "Brand margins, freight per tonne, dealer credit and project payment delays decide profit.",
        "primary_constraint": "Contractors and masons steer material choice, and every project expects credit.",
        "competitor_lenses": ["large cement and steel brands", "local dealers", "contractors and masons"],
        "durability_note": "Construction demand tracks India's long build-out; dealers last on credit discipline and contractor loyalty."},
    "LOCAL_SERVICES": {"label": "Local services", "domain": "GENERAL_BUSINESS", "density": 68, "durability": 60,
        "customer_mode": "B2C", "business_model": "local service business",
        "unit_economic_law": "Worker utilisation, travel time between jobs and repeat bookings decide margin.",
        "primary_constraint": "Customers trust known local workers; reliability and safety must beat word of mouth.",
        "competitor_lenses": ["service chains", "neighbourhood workers", "service apps"],
        "durability_note": "Services last on repeat customers and reliable staff; the hard part is keeping good workers."},
}

LOCAL_HABITS: tuple[Entry, ...] = (
    ("Excel sheets and paper registers", HABIT, "owner-maintained spreadsheets, notebooks and registers for records", 85,
     ("excel", "register", "registers", "manual", "record", "records", "ledger", "attendance", "payroll", "inventory", "accounts", "billing", "stock", "spreadsheet")),
    ("WhatsApp groups and phone calls", HABIT, "orders, updates and coordination done over WhatsApp and calls", 88,
     ("whatsapp", "order", "orders", "coordination", "group", "groups", "call", "calls", "booking", "bookings", "supplier", "suppliers")),
    ("Cash and informal credit (udhaar)", HABIT, "cash payments and trust-based credit between known parties", 86,
     ("credit", "cash", "loan", "loans", "udhaar", "interest", "upfront", "capital", "payment", "payments")),
    ("Doing it yourself or with family help", HABIT, "the buyer or family members doing the task themselves", 80,
     ("home", "family", "parents", "self", "walk", "walking", "cook", "cooking", "cleaning", "time", "busy")),
    ("Word of mouth and trusted local contacts", HABIT, "choosing whoever a neighbour, relative or colleague recommends", 84,
     ("local", "village", "villages", "neighbour", "society", "referral", "referrals", "trust", "rural", "community", "nearby")),
    ("Free content and self-study", HABIT, "free YouTube videos, guidebooks and peer notes", 82,
     ("study", "exam", "exams", "revision", "learning", "students", "student", "notes", "youtube", "concepts")),
)

POOL: dict[str, tuple[Entry, ...]] = {
    "QUICK_COMMERCE": (
        ("Reliance JioMart", MNC, "Reliance Retail's grocery ordering backed by its store network", 92, ("grocery", "groceries", "essentials", "delivery", "store")),
        ("Amazon India (Fresh and Now)", MNC, "Amazon's grocery and fast-delivery service in metros", 88, ("grocery", "delivery", "fast", "online", "pet", "supplies")),
        ("DMart (Avenue Supermarts)", MNC, "value supermarket chain with DMart Ready online orders", 86, ("grocery", "value", "discount", "essentials", "supermarket")),
        ("Tata BigBasket", MNC, "Tata-owned online grocery including bb now quick delivery", 84, ("grocery", "groceries", "subscription", "fresh", "delivery")),
        ("Neighbourhood kirana with home delivery", TRAD, "corner store that delivers on a phone call and gives credit", 90, ("kirana", "grocery", "essentials", "apartment", "apartments", "society", "late", "closed")),
        ("Local pet shops and vet-clinic counters", TRAD, "neighbourhood pet supply stores and vet clinics selling food", 76, ("pet", "pets", "dog", "dogs", "cat", "cats", "pet food")),
        ("Local supermarkets and chemists", TRAD, "standalone supermarkets and pharmacies open late", 72, ("supermarket", "medicine", "late", "night", "pharmacy")),
        ("Zepto", STARTUP, "10-minute grocery delivery from dark stores", 90, ("dark", "minute", "minutes", "instant", "grocery", "delivery")),
        ("Blinkit (Eternal)", STARTUP, "quick-commerce arm of Eternal (Zomato)", 92, ("dark", "minute", "minutes", "instant", "delivery", "grocery")),
        ("Swiggy Instamart", STARTUP, "Swiggy's quick-commerce grocery service", 88, ("dark", "minute", "instant", "delivery", "grocery")),
        ("Supertails", STARTUP, "online pet food, supplies and vet consultation", 68, ("pet", "pets", "dog", "cat", "pet food")),
    ),
    "B2B_SAAS": (
        ("Tally Solutions", MNC, "default accounting and GST software for Indian small businesses", 90, ("accounting", "gst", "invoice", "billing", "payroll", "sme", "small", "accounts")),
        ("Zoho", MNC, "Indian suite of CRM, finance, HR and payroll apps", 88, ("crm", "payroll", "hr", "finance", "sme", "suite", "small")),
        ("SAP India", MNC, "enterprise ERP used by large and mid-size manufacturers", 88, ("erp", "enterprise", "manufacturing", "manufacturers", "factory", "factories", "plant")),
        ("Microsoft Dynamics 365", MNC, "Microsoft's ERP and CRM for mid-size firms", 80, ("erp", "crm", "enterprise", "sales")),
        ("Local CA and payroll outsourcing firms", TRAD, "chartered accountants and agencies that run payroll, PF, ESI and GST filing", 84, ("payroll", "salary", "pf", "esi", "gst", "tax", "compliance", "accounts", "ca")),
        ("Local IT vendors and custom software shops", TRAD, "small firms that build or resell software to local businesses", 70, ("software", "custom", "attendance", "biometric", "it")),
        ("Biometric attendance machine dealers", TRAD, "dealers selling fingerprint/face attendance devices with basic software", 74, ("attendance", "biometric", "factory", "factories", "shift")),
        ("Keka", STARTUP, "HR, attendance and payroll software for Indian SMEs", 76, ("hr", "payroll", "attendance", "employee", "employees", "salary")),
        ("Darwinbox", STARTUP, "HR platform for large Indian employers", 80, ("hr", "enterprise", "employee", "employees", "payroll")),
        ("Freshworks", STARTUP, "customer support and CRM software", 84, ("crm", "support", "customer", "sales")),
        ("Razorpay (RazorpayX Payroll)", STARTUP, "payments company with payroll and payouts product", 82, ("payroll", "payments", "salary", "payouts")),
    ),
    "MARKETPLACE": (
        ("Amazon India", MNC, "largest general e-commerce marketplace", 92, ("marketplace", "online", "sellers", "buyers", "products")),
        ("Flipkart (Walmart)", MNC, "Walmart-owned e-commerce marketplace", 92, ("marketplace", "online", "sellers", "fashion", "electronics")),
        ("IndiaMART", MNC, "listed B2B directory connecting buyers and suppliers", 84, ("b2b", "suppliers", "supplier", "wholesale", "manufacturers", "buyers")),
        ("Justdial", MNC, "listed local-business search and leads service", 78, ("local", "services", "service", "search", "leads")),
        ("Commission agents and brokers", TRAD, "arhtiyas, property and trade brokers who match buyers and sellers for a cut", 86, ("broker", "brokers", "commission", "mandi", "property", "rental", "agent", "agents")),
        ("Wholesale markets and trade fairs", TRAD, "physical bazaars and exhibitions where trade relationships form", 76, ("wholesale", "trade", "market", "bazaar", "fair")),
        ("Urban Company", STARTUP, "home-services marketplace with trained professionals", 86, ("services", "service", "home", "salon", "cleaning", "repair")),
        ("Meesho", STARTUP, "low-price social commerce marketplace", 86, ("resellers", "fashion", "cheap", "value", "sellers")),
        ("Udaan", STARTUP, "B2B e-commerce for retailers", 76, ("b2b", "retailers", "wholesale", "kirana")),
    ),
    "HARDWARE_CAPEX": (
        ("Larsen & Toubro", MNC, "engineering and industrial equipment conglomerate", 90, ("industrial", "equipment", "engineering", "plant", "infrastructure")),
        ("Siemens India", MNC, "industrial automation, drives and electrical equipment", 88, ("automation", "industrial", "sensor", "sensors", "factory", "plc")),
        ("Bosch India", MNC, "auto components, sensors and power tools", 86, ("sensor", "sensors", "automotive", "tools", "auto")),
        ("Havells", MNC, "electrical equipment and consumer durables brand", 82, ("electrical", "appliances", "wires", "fans", "lighting")),
        ("Imported equipment dealers", TRAD, "traders importing cheaper machines and parts, mostly from China", 84, ("import", "imported", "cheap", "china", "device", "devices", "parts")),
        ("Local fabrication and repair workshops", TRAD, "workshops that build, modify and repair equipment locally", 78, ("repair", "fabrication", "maintenance", "workshop", "spares")),
        ("Ather Energy", STARTUP, "electric scooter maker with own charging network", 80, ("ev", "electric", "scooter", "battery", "charging")),
        ("ideaForge", STARTUP, "listed Indian drone maker for defence and industry", 76, ("drone", "drones", "uav", "survey")),
        ("Log9 Materials", STARTUP, "battery technology for EVs and storage", 66, ("battery", "batteries", "storage", "ev")),
    ),
    "DEEPTECH": (
        ("Bharat Electronics (BEL)", MNC, "public-sector defence electronics maker", 88, ("defence", "electronics", "radar", "government")),
        ("Hindustan Aeronautics (HAL)", MNC, "public-sector aerospace manufacturer", 88, ("aerospace", "aircraft", "defence")),
        ("Tata Advanced Systems", MNC, "Tata group aerospace and defence manufacturing", 84, ("aerospace", "defence", "satellite")),
        ("TCS and Infosys AI practices", MNC, "IT services majors selling AI and analytics projects", 86, ("ai", "computer", "vision", "analytics", "software", "industrial")),
        ("Engineering consultancies and in-house R&D", TRAD, "consultants and company R&D teams solving the problem internally", 74, ("research", "consulting", "engineering", "testing", "inspection")),
        ("IIT and university contract research", TRAD, "academic labs doing paid industry research", 68, ("research", "lab", "university", "prototype")),
        ("Skyroot Aerospace", STARTUP, "private small-satellite launch vehicles", 78, ("launch", "rocket", "space", "satellite")),
        ("Pixxel", STARTUP, "hyperspectral earth-imaging satellites", 74, ("satellite", "imaging", "remote", "sensing", "earth")),
        ("Detect Technologies", STARTUP, "AI inspection and safety monitoring for heavy industry", 72, ("inspection", "computer", "vision", "industrial", "safety")),
    ),
    "CONSUMER_SOCIAL": (
        ("Meta (Instagram, WhatsApp, Facebook)", MNC, "dominant social, messaging and community platforms", 97, ("social", "community", "friends", "creators", "creator", "share", "chat")),
        ("YouTube (Google)", MNC, "video platform and creator economy", 95, ("video", "videos", "creators", "creator", "content")),
        ("Offline clubs, RWAs and community groups", TRAD, "resident associations, clubs and religious or hobby groups", 76, ("community", "club", "clubs", "society", "events", "meetup")),
        ("Local event and meetup organisers", TRAD, "people who run recurring offline gatherings", 68, ("events", "meetup", "gathering", "offline")),
        ("ShareChat and Moj (Mohalla Tech)", STARTUP, "regional-language social and short-video apps", 80, ("regional", "language", "short", "video", "vernacular")),
        ("Josh (VerSe Innovation)", STARTUP, "short-video app with regional reach", 72, ("short", "video", "regional")),
        ("Pratilipi", STARTUP, "regional-language stories and audio platform", 66, ("stories", "writing", "audio", "regional")),
    ),
    "HYPERLOCAL_LOGISTICS": (
        ("India Post", MNC, "government postal network reaching almost every village", 88, ("rural", "village", "villages", "parcel", "remote", "post")),
        ("Delhivery", MNC, "listed express parcel and freight network", 88, ("parcel", "courier", "ecommerce", "shipment", "warehouse")),
        ("Blue Dart (DHL)", MNC, "premium express courier owned by DHL", 86, ("courier", "express", "urgent", "medicine", "medicines")),
        ("Transport Corporation of India", MNC, "listed road, rail and sea freight company", 80, ("truck", "freight", "transport", "fleet")),
        ("Local transporters and tempo operators", TRAD, "owner-driven tempos and trucks booked by phone", 88, ("tempo", "truck", "transport", "fleet", "driver", "drivers", "goods")),
        ("Courier franchise counters", TRAD, "DTDC-style franchise and local courier shops", 76, ("courier", "parcel", "local")),
        ("Porter", STARTUP, "app-based intra-city goods transport", 82, ("intra", "city", "goods", "tempo", "transport", "movers")),
        ("Shadowfax", STARTUP, "last-mile delivery partner for e-commerce and food", 78, ("last", "mile", "delivery", "ecommerce", "riders")),
        ("Skye Air", STARTUP, "drone delivery service for parcels and medicines", 62, ("drone", "drones", "medicine", "medicines", "remote")),
    ),
    "D2C_BRAND": (
        ("Hindustan Unilever", MNC, "largest FMCG company with deep rural and urban distribution", 95, ("skincare", "beauty", "personal", "care", "soap", "fmcg")),
        ("ITC", MNC, "FMCG, foods and personal-care conglomerate", 90, ("foods", "snacks", "personal", "care", "fmcg")),
        ("Titan Company", MNC, "Tata watches, eyewear and jewellery brands", 88, ("watches", "jewellery", "eyewear", "premium", "gifts")),
        ("Aditya Birla Fashion and Reliance Trends", MNC, "large apparel retail brands", 86, ("fashion", "apparel", "clothing", "clothes")),
        ("Unbranded local manufacturers", TRAD, "local makers selling cheaper products through kiranas and haats", 86, ("cheap", "local", "value", "affordable", "unbranded")),
        ("Local boutiques and tailors", TRAD, "neighbourhood stores and tailors for custom clothing", 74, ("fashion", "clothing", "custom", "boutique")),
        ("Honasa (Mamaearth)", STARTUP, "listed digital-first personal-care brand house", 80, ("skincare", "beauty", "personal", "care", "natural")),
        ("boAt", STARTUP, "audio and wearables brand", 82, ("audio", "electronics", "earphones", "wearables")),
        ("Nykaa", STARTUP, "beauty and fashion e-commerce with own brands", 86, ("beauty", "cosmetics", "fashion", "skincare")),
        ("Heads Up For Tails", STARTUP, "pet-care brand with stores and online sales", 66, ("pet", "pets", "dog", "cat")),
    ),
    "FINTECH": (
        ("State Bank of India", MNC, "largest public-sector bank with MSME and rural lending", 95, ("bank", "loan", "loans", "msme", "credit", "rural", "working", "capital")),
        ("HDFC Bank and ICICI Bank", MNC, "large private banks with business loans and merchant services", 93, ("bank", "loan", "business", "merchant", "credit", "working", "capital")),
        ("Bajaj Finance", MNC, "large NBFC for consumer and small-business loans", 90, ("nbfc", "loan", "loans", "emi", "credit", "consumer", "sme")),
        ("LIC", MNC, "state-owned life insurer with agent network", 92, ("insurance", "life", "policy", "agent")),
        ("Local moneylenders (sahukars)", TRAD, "informal lenders charging high interest with fast cash", 86, ("moneylender", "interest", "loan", "credit", "cash", "short-term", "urgent")),
        ("Supplier and distributor credit", TRAD, "distributors giving stock on credit to trusted shops", 88, ("supplier", "suppliers", "distributor", "distributors", "kirana", "stock", "credit", "upfront")),
        ("Cooperative banks and chit funds", TRAD, "local co-op banks, credit societies and chit groups", 80, ("cooperative", "chit", "society", "savings", "rural")),
        ("PhonePe", STARTUP, "UPI payments app with merchant lending partnerships", 92, ("upi", "payments", "merchant", "qr")),
        ("Paytm", STARTUP, "payments and merchant lending platform", 86, ("upi", "payments", "merchant", "lending")),
        ("Khatabook and OkCredit", STARTUP, "digital ledgers for shopkeepers' credit tracking", 78, ("ledger", "udhaar", "kirana", "credit", "shop")),
        ("Lendingkart", STARTUP, "online working-capital loans for small businesses", 70, ("working", "capital", "sme", "loan", "loans")),
    ),
    "HEALTHTECH": (
        ("Apollo Hospitals and Apollo 24|7", MNC, "hospital chain with pharmacies and online consults", 92, ("hospital", "doctor", "pharmacy", "pharmacies", "medicine", "medicines", "consultation")),
        ("Tata 1mg", MNC, "Tata-owned online pharmacy and lab tests", 86, ("pharmacy", "medicine", "medicines", "online", "lab")),
        ("Dr Lal PathLabs and Metropolis", MNC, "listed diagnostic lab chains", 86, ("diagnostic", "lab", "test", "tests", "pathology")),
        ("Government PHCs and Jan Aushadhi stores", MNC, "public health centres and low-cost generic medicine shops", 84, ("rural", "government", "primary", "health", "centres", "generic", "village", "villages")),
        ("Neighbourhood chemists", TRAD, "local pharmacies with credit and personal trust", 92, ("chemist", "pharmacy", "pharmacies", "medicine", "medicines")),
        ("Local clinics and family doctors", TRAD, "general practitioners who know the patient's history", 86, ("doctor", "clinic", "patient", "patients", "consultation")),
        ("Medicine distributors and stockists", TRAD, "wholesale distributors supplying pharmacies by road", 82, ("distributor", "distribution", "supply", "stock", "medicine", "medicines", "reach")),
        ("PharmEasy", STARTUP, "online pharmacy and diagnostics", 76, ("pharmacy", "medicine", "medicines", "online")),
        ("Practo", STARTUP, "doctor discovery, appointments and clinic software", 78, ("doctor", "clinic", "appointment", "appointments")),
        ("Skye Air", STARTUP, "drone delivery service including medicines", 62, ("drone", "drones", "remote", "hill", "delivery")),
    ),
    "EDTECH": (
        ("Allen Career Institute", MNC, "largest offline coaching network for JEE/NEET", 90, ("coaching", "jee", "neet", "exam", "exams", "entrance")),
        ("Aakash Educational Services", MNC, "national coaching chain for school and entrance exams", 84, ("coaching", "neet", "exam", "exams", "school")),
        ("YouTube education (Google)", MNC, "free video lessons from thousands of teachers", 92, ("free", "video", "videos", "revision", "lessons", "youtube")),
        ("Arihant, S. Chand and guidebook publishers", MNC, "exam guides and sample papers sold in every bookshop", 82, ("exam", "exams", "revision", "board", "class", "sample")),
        ("Local tuition centres and coaching classes", TRAD, "neighbourhood tuition run by teachers and small institutes", 94, ("tuition", "coaching", "class", "students", "student", "school", "parents")),
        ("Home tutors", TRAD, "teachers visiting homes for one-on-one tuition", 86, ("tutor", "tutors", "home", "parents", "one-on-one")),
        ("Physics Wallah", STARTUP, "low-price online and offline test prep", 88, ("exam", "exams", "jee", "neet", "affordable", "students")),
        ("Vedantu and Unacademy", STARTUP, "online live classes and test prep", 80, ("live", "online", "classes", "exam")),
        ("Teachmint and Classplus", STARTUP, "software for tutors and coaching institutes", 72, ("teachers", "tutors", "institute", "fees", "coaching")),
    ),
    "GENERAL_BUSINESS": (
        ("Reliance Retail", MNC, "India's largest retailer across grocery, fashion and electronics", 92, ("retail", "store", "consumer")),
        ("Tata group businesses", MNC, "Tata companies across retail, services and manufacturing", 90, ("services", "manufacturing", "retail")),
        ("Amazon India", MNC, "online marketplace and logistics", 92, ("online", "ecommerce", "delivery")),
        ("Established local businesses in the same trade", TRAD, "existing owner-run businesses already serving these buyers", 86, ("local", "shop", "business", "service")),
        ("Family-run SMEs", TRAD, "small firms with long relationships and low overheads", 82, ("sme", "family", "small", "traders")),
        ("Khatabook", STARTUP, "digital ledger for small businesses", 74, ("ledger", "credit", "shop")),
        ("Razorpay", STARTUP, "payments and business banking for online businesses", 82, ("payments", "online", "invoice")),
    ),
    "AGRI_DAIRY": (
        ("Amul (GCMMF)", MNC, "India's largest dairy cooperative, including cattle feed plants", 96, ("milk", "dairy", "cooperative", "cattle", "feed", "farmers")),
        ("Godrej Agrovet", MNC, "listed maker of cattle and poultry feed and agri inputs", 86, ("feed", "cattle", "poultry", "animal", "dairy")),
        ("Cargill India", MNC, "global agribusiness selling animal nutrition and feed", 80, ("feed", "animal", "nutrition", "cattle")),
        ("IFFCO and state fertiliser cooperatives", MNC, "cooperatives selling fertiliser and inputs through village societies", 88, ("fertiliser", "fertilizer", "inputs", "cooperative", "farmers", "crop")),
        ("ITC Agri (e-Choupal)", MNC, "ITC's farmer procurement and input network", 80, ("farmers", "procurement", "crop", "produce")),
        ("Village feed and fodder dealers", TRAD, "local shops selling cattle feed, oilcake and fodder on credit", 88, ("feed", "fodder", "cattle", "dealer", "village", "credit", "bag", "bags")),
        ("Village milk cooperative societies", TRAD, "milk collection centres that also sell feed and supplements to members", 88, ("milk", "cooperative", "collection", "dairy", "centres", "centers")),
        ("Mandi commission agents (arhtiyas)", TRAD, "agents who buy produce and give farmers advances", 84, ("mandi", "produce", "crop", "crops", "vegetables", "advance")),
        ("Agri-input shops", TRAD, "seed, fertiliser and pesticide shops advising farmers", 86, ("seed", "seeds", "fertiliser", "pesticide", "inputs", "agri")),
        ("DeHaat", STARTUP, "agri-input and advisory network through village centres", 72, ("agri", "inputs", "farmers", "advisory")),
        ("Country Delight", STARTUP, "subscription delivery of milk and dairy products", 78, ("milk", "subscription", "dairy", "daily")),
        ("Animall", STARTUP, "app for cattle trading and dairy-farmer services", 60, ("cattle", "cows", "buffalo", "dairy", "animal")),
    ),
    "FOOD_SERVICE": (
        ("Zomato and Swiggy food delivery", MNC, "listed platforms that control food-delivery discovery", 94, ("delivery", "restaurant", "online", "order", "orders", "food")),
        ("Haldiram's", MNC, "large snacks, sweets and quick-service restaurant brand", 90, ("snacks", "sweets", "meals", "restaurant", "vegetarian")),
        ("Jubilant FoodWorks (Domino's)", MNC, "largest pizza and QSR operator", 88, ("pizza", "qsr", "fast", "food", "delivery")),
        ("Compass and Sodexo catering", MNC, "corporate and institutional canteen operators", 82, ("office", "corporate", "canteen", "catering", "employees")),
        ("Home cooks and tiffin aunties", TRAD, "home kitchens supplying daily tiffins by word of mouth", 88, ("tiffin", "home-cooked", "homemade", "home", "meal", "meals", "lunch")),
        ("Local messes and dhabas", TRAD, "cheap daily-meal messes near offices, colleges and highways", 88, ("mess", "meal", "meals", "students", "affordable", "daily", "lunch", "dinner")),
        ("Neighbourhood restaurants and sweet shops", TRAD, "owner-run eateries with loyal local customers", 84, ("restaurant", "restaurants", "cafe", "sweets", "eatery")),
        ("Rebel Foods", STARTUP, "cloud-kitchen operator behind Faasos and Behrouz", 80, ("cloud", "kitchen", "delivery", "brands")),
        ("Curefoods (EatFit)", STARTUP, "cloud-kitchen brands focused on healthy meals", 68, ("healthy", "meals", "diet", "cloud", "kitchen")),
        ("Wow! Momo and Chai Point", STARTUP, "venture-funded QSR chains", 70, ("qsr", "snacks", "chai", "tea", "momo")),
    ),
    "RETAIL_TRADING": (
        ("Reliance Retail", MNC, "largest retailer, including Smart Bazaar and Metro wholesale", 95, ("retail", "grocery", "wholesale", "store", "fashion")),
        ("DMart (Avenue Supermarts)", MNC, "value supermarket chain", 90, ("grocery", "value", "supermarket", "discount")),
        ("Trent (Westside, Zudio)", MNC, "Tata fashion retail chains", 88, ("fashion", "clothing", "apparel")),
        ("Amazon India and Flipkart", MNC, "online marketplaces competing on price and range", 92, ("online", "electronics", "price", "products")),
        ("Kiranas and general stores", TRAD, "neighbourhood shops with credit and home delivery", 95, ("kirana", "shop", "shops", "store", "grocery", "general")),
        ("Wholesale bazaars and distributors", TRAD, "traditional wholesale markets and FMCG distributors", 88, ("wholesale", "distributor", "distributors", "trading", "bazaar", "traders")),
        ("Local dealers and stockists", TRAD, "authorised and unauthorised dealers holding stock", 84, ("dealer", "dealers", "stockist", "stockists", "dealership")),
        ("Udaan", STARTUP, "B2B e-commerce for small retailers", 76, ("b2b", "retailers", "kirana", "wholesale")),
        ("Jumbotail", STARTUP, "B2B grocery supply and store tech for kiranas", 70, ("kirana", "grocery", "b2b", "supply")),
    ),
    "MANUFACTURING": (
        ("Larsen & Toubro", MNC, "engineering and manufacturing conglomerate", 90, ("engineering", "industrial", "fabrication", "heavy")),
        ("Tata Steel and JSW Steel", MNC, "integrated steel makers", 92, ("steel", "metal", "metals", "sheet")),
        ("Godrej & Boyce", MNC, "diversified manufacturer of storage, furniture and engineering goods", 84, ("furniture", "storage", "appliances", "engineering")),
        ("Bharat Forge", MNC, "forging and auto-component exporter", 84, ("forging", "components", "auto", "automotive", "parts")),
        ("MSME job-work units", TRAD, "small factories doing contract manufacturing at low overhead", 90, ("factory", "factories", "msme", "job", "work", "contract", "manufacturing", "unit")),
        ("Imports through traders", TRAD, "traders bringing cheaper finished goods from China and elsewhere", 86, ("import", "imports", "china", "cheap", "price")),
        ("Local fabrication workshops", TRAD, "welding, machining and fabrication shops", 80, ("fabrication", "welding", "machining", "workshop")),
        ("Zetwerk", STARTUP, "contract-manufacturing network for industrial buyers", 80, ("manufacturing", "contract", "parts", "components")),
        ("Moglix", STARTUP, "B2B supply of industrial tools and MRO goods", 74, ("industrial", "tools", "mro", "supplies")),
        ("OfBusiness", STARTUP, "raw-material supply with credit to SMEs", 80, ("raw", "materials", "credit", "steel", "sme")),
    ),
    "BUILDING_MATERIALS": (
        ("UltraTech Cement (Aditya Birla)", MNC, "India's largest cement maker", 95, ("cement", "concrete", "construction")),
        ("Ambuja and ACC (Adani)", MNC, "major cement brands", 92, ("cement", "construction")),
        ("Tata Tiscon and JSW Neosteel", MNC, "leading TMT steel bar brands", 92, ("steel", "tmt", "bars", "construction")),
        ("Asian Paints", MNC, "largest paint company, now also in home décor and tiles", 92, ("paint", "paints", "tiles", "waterproofing", "decor")),
        ("Kajaria and Somany", MNC, "listed tile makers", 84, ("tiles", "sanitaryware", "flooring")),
        ("Local cement, steel and hardware dealers", TRAD, "dealers who give contractors credit and quick delivery", 92, ("dealer", "dealers", "hardware", "cement", "steel", "credit", "shop")),
        ("Contractors and masons", TRAD, "the people who actually choose brands on site", 90, ("contractor", "contractors", "mason", "masons", "site", "builder", "builders")),
        ("Local brick kilns and sand suppliers", TRAD, "unorganised suppliers of bricks, sand and aggregates", 82, ("brick", "bricks", "sand", "aggregate", "kiln")),
        ("Infra.Market", STARTUP, "construction materials supply and private-label brands", 82, ("construction", "materials", "procurement", "supply")),
        ("OfBusiness", STARTUP, "raw-material supply with credit to builders and SMEs", 80, ("raw", "materials", "credit", "steel")),
        ("Brick&Bolt", STARTUP, "tech-enabled home construction company", 66, ("home", "construction", "house", "builder")),
    ),
    "LOCAL_SERVICES": (
        ("Brand-authorised service centres", MNC, "Samsung, LG, Voltas and similar official repair networks", 84, ("repair", "appliance", "appliances", "ac", "service")),
        ("Lakmé Salon and Naturals chains", MNC, "large salon chains", 82, ("salon", "beauty", "grooming", "haircut")),
        ("Justdial", MNC, "listed local-business search and leads service", 78, ("local", "service", "services", "search")),
        ("Neighbourhood workers known by word of mouth", TRAD, "maids, cooks, drivers, walkers and repairmen hired through contacts", 92, ("maid", "cook", "driver", "walker", "walking", "local", "neighbour", "busy")),
        ("Local salons, tailors, dhobis and repair shops", TRAD, "owner-run service shops with loyal customers", 88, ("salon", "tailor", "laundry", "dhobi", "repair", "grooming")),
        ("Local vets and pet groomers", TRAD, "vet clinics and groomers serving pet owners", 78, ("pet", "pets", "dog", "dogs", "grooming", "vet")),
        ("Urban Company", STARTUP, "home-services marketplace", 86, ("home", "services", "cleaning", "salon", "repair")),
        ("NoBroker Services", STARTUP, "home services bundled with rentals", 72, ("home", "services", "rental", "moving")),
        ("Wiggles and Supertails", STARTUP, "pet-care brands offering vet and grooming services", 64, ("pet", "pets", "dog", "dogs", "grooming", "vet")),
    ),
}

# Whole-word sector keywords (plurals are matched automatically).
SECTOR_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("QUICK_COMMERCE", ("quick commerce", "quick-commerce", "10 minute", "15 minute", "instant delivery", "ultra fast grocery", "grocery delivery", "daily essentials", "dark store", "darkstore")),
    ("AGRI_DAIRY", ("dairy", "milk", "cattle", "cow", "buffalo", "farmer", "farm", "agri", "agriculture", "crop", "fodder", "poultry", "fertiliser", "fertilizer", "seed", "mandi", "harvest", "tractor")),
    ("FOOD_SERVICE", ("restaurant", "tiffin", "cafe", "catering", "caterer", "cloud kitchen", "mess", "dhaba", "meal", "food truck", "canteen", "bakery", "home-cooked", "home cooked")),
    ("RETAIL_TRADING", ("retail", "kirana", "wholesale", "trading", "trader", "shop", "showroom", "stockist", "general store", "supermarket")),
    ("MANUFACTURING", ("manufacturing", "manufacture", "manufacturer", "factory", "fabrication", "job work", "msme unit", "production line", "plant", "forging", "casting", "packaging")),
    ("BUILDING_MATERIALS", ("cement", "steel", "tmt", "construction", "building material", "tiles", "paint", "sand", "brick", "contractor", "mason", "hardware store", "plywood", "sanitaryware")),
    ("LOCAL_SERVICES", ("salon", "laundry", "dog walking", "pet grooming", "grooming", "repair service", "cleaning service", "maid", "tailor", "plumber", "electrician", "home service", "walk")),
    ("HARDWARE_CAPEX", ("hardware", "device", "sensor", "robot", "manufacturing equipment", "capex", "bom", "battery", "industrial equipment", "cold chain", "drone", "ev", "machine")),
    ("DEEPTECH", ("deeptech", "deep tech", "semiconductor", "aerospace", "biotech", "quantum", "industrial ai", "computer vision", "satellite", "remote sensing", "advanced materials", "robotics")),
    ("MARKETPLACE", ("marketplace", "two sided", "two-sided", "buyers and sellers", "supply and demand", "matchmaking", "broker", "aggregator")),
    ("HYPERLOCAL_LOGISTICS", ("logistics", "fleet", "dispatch", "last mile", "warehouse", "shipment", "courier", "parcel", "freight", "transporter")),
    ("FINTECH", ("fintech", "upi", "payment", "lending", "credit", "ledger", "invoice", "wallet", "insurance", "loan", "working capital", "nbfc", "interest")),
    ("HEALTHTECH", ("healthtech", "health tech", "clinic", "patient", "doctor", "pharmacy", "medical", "medicine", "hospital", "diagnostic", "health centre", "health center", "chemist")),
    ("EDTECH", ("edtech", "ed tech", "education", "learning", "tuition", "classroom", "student", "exam", "coaching", "school", "revision", "lesson")),
    ("D2C_BRAND", ("d2c", "direct to consumer", "consumer brand", "skincare", "fashion brand", "beauty brand", "apparel", "cosmetics")),
    ("CONSUMER_SOCIAL", ("social network", "community app", "creator network", "social app", "news feed", "social feed", "friends", "consumer app", "gen z", "dating")),
    ("B2B_SAAS", ("saas", "b2b software", "enterprise software", "workflow software", "api platform", "software", "procurement", "approval workflow", "dashboard", "subscription software", "payroll", "erp", "crm")),
)

RECURRING_WORDS = ("subscription", "monthly", "per month", "every month", "contract", "amc", "retainer", "repeat", "weekly", "daily")
NECESSITY_WORDS = ("milk", "food", "meal", "meals", "medicine", "medicines", "feed", "fodder", "cement", "grocery", "groceries", "school", "exam", "exams", "salary", "payroll", "water", "electricity", "health")
WORKING_CAPITAL_WORDS = ("credit", "inventory", "stock", "upfront", "loan", "lending", "advance", "receivable", "warehouse")
COMMON_CHANNEL_WORDS = ("whatsapp", "instagram", "facebook", "ads", "referral", "referrals", "word of mouth", "dealer", "dealers", "distributor", "distributors", "field agents", "youtube", "google")

FOREIGN_MARKERS = (
    "london", "united kingdom", "england", "britain", "usa", "united states", "america", "new york", "california",
    "san francisco", "canada", "toronto", "australia", "sydney", "dubai", "uae", "abu dhabi", "singapore",
    "europe", "germany", "berlin", "paris", "france", "japan", "tokyo", "china", "beijing", "saudi", "riyadh",
    "gbp", "usd", "eur", "aud", "cad", "aed", "dollar", "dollars", "pound", "pounds", "euro", "euros",
)
FOREIGN_SYMBOLS = ("£", "$", "€")
INDIA_MARKERS = ("india", "indian", "rs", "inr", "₹", "rupee", "rupees", "lakh", "crore")
