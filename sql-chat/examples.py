"""Example questions for the "Why natural language?" tab (database: techmart).

Each example records what the model must know that is NOT stored in the database,
a reference query (checked against techmart on 2026-12-01), and what writing that
query by hand would take. "Today" is the date the app passes to Claude.
"""

GROUPS = [
    {
        "title": "🗺️ Geography the database doesn't store",
        "lead": "There is no region or coast column. The model brings the map.",
        "examples": [
            {
                "question": "Which companies are located on the East Coast?",
                "knows": "Which US states touch the Atlantic: ME, NH, MA, RI, CT, NY, NJ, DE, MD, VA, NC, SC, GA, FL.",
                "sql": """SELECT company_name, city, state_province
FROM companies
WHERE country = 'USA'
  AND state_province IN ('Maine', 'New Hampshire', 'Massachusetts', 'Rhode Island',
                         'Connecticut', 'New York', 'New Jersey', 'Delaware', 'Maryland',
                         'Virginia', 'North Carolina', 'South Carolina', 'Georgia', 'Florida')
ORDER BY company_name""",
                "yourself": "Look up the list of Atlantic states, type 14 names correctly.",
            },
            {
                "question": "Which of our stores are in the Midwest?",
                "knows": "The Census Bureau's Midwest: IL, IN, IA, KS, MI, MN, MO, NE, ND, OH, SD, WI.",
                "sql": """SELECT store_name, city, state
FROM stores
WHERE state IN ('IL', 'IN', 'IA', 'KS', 'MI', 'MN', 'MO', 'NE', 'ND', 'OH', 'SD', 'WI')
ORDER BY state, city""",
                "yourself": "Know the 12 states and their two-letter codes. Two of these cities are fictional; "
                            "the model places them by their state alone.",
            },
            {
                "question": "Which stores are within 50 miles of Dallas?",
                "knows": "Where Dallas is (about 32.78° N, 96.80° W), and MySQL's ST_Distance_Sphere, which returns meters.",
                "sql": """SELECT store_name, city,
       ROUND(ST_Distance_Sphere(POINT(longitude, latitude),
                                POINT(-96.7970, 32.7767)) / 1609.344, 1) AS miles_from_dallas
FROM stores
HAVING miles_from_dallas <= 50
ORDER BY miles_from_dallas""",
                "yourself": "Find Dallas's coordinates, know a spatial function exists, remember it wants "
                            "longitude first, convert meters to miles.",
            },
            {
                "question": "Which companies are headquartered outside North America?",
                "knows": "Which countries are in North America.",
                "sql": """SELECT company_name, city, country
FROM companies
WHERE country NOT IN ('USA', 'Canada', 'Mexico')
ORDER BY country, company_name""",
                "yourself": "Easy, but only once you have turned a continent into a list of countries.",
            },
        ],
    },
    {
        "title": "📅 Time, the way people talk about it",
        "lead": "Dates are stored as dates. \"Holiday season\" and \"last year\" are not.",
        "examples": [
            {
                "question": "What were total sales during last year's holiday season?",
                "knows": "Today's date (so \"last year\" is 2025) and a working definition of the holiday "
                         "season: Black Friday (Nov 28, 2025) through Dec 31.",
                "sql": """SELECT ROUND(SUM(quantity * unit_price), 2) AS holiday_revenue,
       SUM(quantity) AS units_sold
FROM sales
WHERE sale_date BETWEEN '2025-11-28' AND '2025-12-31'""",
                "yourself": "Work out when Thanksgiving fell in 2025 and decide what \"holiday season\" means.",
            },
            {
                "question": "How did revenue in the third quarter of 2026 compare with the same quarter last year?",
                "knows": "Q3 = July to September; how to compute a percentage change.",
                "sql": """SELECT ROUND(SUM(CASE WHEN YEAR(sale_date) = 2026 THEN quantity * unit_price END), 2) AS q3_2026,
       ROUND(SUM(CASE WHEN YEAR(sale_date) = 2025 THEN quantity * unit_price END), 2) AS q3_2025,
       ROUND(100 * (SUM(CASE WHEN YEAR(sale_date) = 2026 THEN quantity * unit_price END)
                  / SUM(CASE WHEN YEAR(sale_date) = 2025 THEN quantity * unit_price END) - 1), 1) AS pct_change
FROM sales
WHERE QUARTER(sale_date) = 3 AND YEAR(sale_date) IN (2025, 2026)""",
                "yourself": "Conditional aggregation: two sums in one pass, then a ratio.",
            },
            {
                "question": "Do weekends sell more than weekdays?",
                "knows": "Which days are the weekend (MySQL's DAYOFWEEK: 1 = Sunday, 7 = Saturday), and that a "
                         "fair comparison is per day, because there are 5 weekdays and 2 weekend days.",
                "sql": """SELECT CASE WHEN DAYOFWEEK(sale_date) IN (1, 7) THEN 'weekend' ELSE 'weekday' END AS day_type,
       ROUND(SUM(quantity * unit_price) / COUNT(DISTINCT sale_date), 2) AS revenue_per_day
FROM sales
GROUP BY day_type""",
                "yourself": "Remember DAYOFWEEK's numbering, and think to divide by the number of days.",
            },
        ],
    },
    {
        "title": "🗣️ Everyday words, database values",
        "lead": "People say \"phones\" and \"a grand\". The database says Smartphones and 1000.00.",
        "examples": [
            {
                "question": "How many phones under a grand did we sell this year?",
                "knows": "phones = the Smartphones category; a grand = $1,000; this year = 2026.",
                "sql": """SELECT SUM(s.quantity) AS phones_sold
FROM sales AS s
JOIN products AS p ON p.product_id = s.product_id
JOIN categories AS c ON c.category_id = p.category_id
WHERE c.category_name = 'Smartphones'
  AND s.unit_price < 1000
  AND YEAR(s.sale_date) = 2026""",
                "yourself": "Know the category's exact spelling; decide between the price paid and the list price.",
            },
            {
                "question": "Do fitness products sell more in January?",
                "knows": "That \"fitness products\" is the Fitness Equipment category, and to compare January "
                         "with the other months on an average basis.",
                "sql": """SELECT MONTHNAME(s.sale_date) AS month,
       ROUND(SUM(s.quantity) / COUNT(DISTINCT YEAR(s.sale_date)), 1) AS avg_units_per_year
FROM sales AS s
JOIN products AS p ON p.product_id = s.product_id
JOIN categories AS c ON c.category_id = p.category_id
WHERE c.category_name = 'Fitness Equipment'
GROUP BY MONTH(s.sale_date), MONTHNAME(s.sale_date)
ORDER BY MONTH(s.sale_date)""",
                "yourself": "Three-table join plus per-month averages across years.",
            },
        ],
    },
    {
        "title": "🧩 Several steps in one sentence",
        "lead": "One sentence can hide a subquery, a CASE, or a ranking.",
        "examples": [
            {
                "question": "Which stores sold more than the average store in their own state?",
                "knows": "That \"their own state\" means comparing each store with the others in the same state "
                         "(a correlated comparison), only where a state has more than one store.",
                "sql": """WITH store_revenue AS (
    SELECT st.store_id, st.store_name, st.state,
           SUM(s.quantity * s.unit_price) AS revenue
    FROM stores AS st
    JOIN sales AS s ON s.store_id = st.store_id
    GROUP BY st.store_id, st.store_name, st.state
)
SELECT store_name, state, ROUND(revenue, 2) AS revenue,
       ROUND(AVG(revenue) OVER (PARTITION BY state), 2) AS state_average
FROM store_revenue
WHERE state IN (SELECT state FROM stores GROUP BY state HAVING COUNT(*) > 1)
QUALIFY_PLACEHOLDER""",
                "yourself": "A CTE plus a window function (or a correlated subquery), then a filter on it.",
            },
            {
                "question": "What share of revenue comes from each region of the country?",
                "knows": "A map from all 50 state codes to regions (Northeast, Midwest, South, West).",
                "sql": """SELECT CASE
         WHEN st.state IN ('CT','ME','MA','NH','RI','VT','NJ','NY','PA') THEN 'Northeast'
         WHEN st.state IN ('IL','IN','MI','OH','WI','IA','KS','MN','MO','NE','ND','SD') THEN 'Midwest'
         WHEN st.state IN ('DE','FL','GA','MD','NC','SC','VA','WV','AL','KY','MS','TN',
                           'AR','LA','OK','TX','DC') THEN 'South'
         ELSE 'West'
       END AS region,
       ROUND(SUM(s.quantity * s.unit_price), 2) AS revenue,
       ROUND(100 * SUM(s.quantity * s.unit_price) / (SELECT SUM(quantity * unit_price) FROM sales), 1) AS pct_of_total
FROM sales AS s
JOIN stores AS st ON st.store_id = s.store_id
GROUP BY region
ORDER BY revenue DESC""",
                "yourself": "Type the whole state-to-region map without a mistake, plus a share-of-total subquery.",
            },
        ],
    },
    {
        "title": "⚖️ Where it still needs you",
        "lead": "Fluent is not the same as right. These are the ones to read carefully.",
        "examples": [
            {
                "question": "Which is our best-performing store?",
                "knows": "Nothing settles it: \"best\" could mean total revenue (big flagships win) or revenue per "
                         "square foot (small stores can win). The model must pick one and should say which.",
                "sql": """SELECT st.store_name, st.store_type, st.square_feet,
       ROUND(SUM(s.quantity * s.unit_price), 2) AS revenue,
       ROUND(SUM(s.quantity * s.unit_price) / st.square_feet, 2) AS revenue_per_sq_ft
FROM stores AS st
JOIN sales AS s ON s.store_id = st.store_id
GROUP BY st.store_id, st.store_name, st.store_type, st.square_feet
ORDER BY revenue_per_sq_ft DESC
LIMIT 5""",
                "yourself": "The SQL is easy. Deciding what \"best\" means is the real work, and it is yours.",
            },
            {
                "question": "Which products have reviews complaining about battery life?",
                "knows": "SQL cannot read meaning. LIKE '%battery%' also finds \"battery easily lasts all day\", "
                         "so the query leans on low ratings to stand in for \"complaining\".",
                "sql": """SELECT p.product_name, r.rating, r.review_text
FROM reviews AS r
JOIN products AS p ON p.product_id = r.product_id
WHERE r.review_text LIKE '%battery%'
  AND r.rating <= 2
ORDER BY p.product_name""",
                "yourself": "Notice that words are not meaning. For reading text, RAG is the better tool.",
            },
            {
                "question": "Which store has the friendliest staff?",
                "knows": "That the reviews table has a store_id and some reviews mention staff. Claude may say "
                         "the data cannot answer this; someone who knows the schema can get partway.",
                "sql": """SELECT st.store_name, COUNT(*) AS staff_mentions, ROUND(AVG(r.rating), 1) AS avg_rating
FROM reviews AS r
JOIN stores AS st ON st.store_id = r.store_id
WHERE r.review_text LIKE '%staff%'
GROUP BY st.store_name
ORDER BY staff_mentions DESC, avg_rating DESC""",
                "yourself": "Knowing your own data still matters: the model only sees column names.",
            },
            {
                "question": "Is our Philadelphia store on the East Coast?",
                "knows": "Pennsylvania has no Atlantic coastline but is often counted as East Coast. "
                         "The answer depends on a definition, not on the data.",
                "sql": """SELECT store_name, city, state
FROM stores
WHERE city = 'Philadelphia'""",
                "yourself": "Decide the definition first; the database cannot settle it.",
            },
        ],
    },
]

# MySQL has no QUALIFY clause; wrap the window function instead.
for group in GROUPS:
    for ex in group["examples"]:
        if "QUALIFY_PLACEHOLDER" in ex["sql"]:
            ex["sql"] = """WITH store_revenue AS (
    SELECT st.store_id, st.store_name, st.state,
           SUM(s.quantity * s.unit_price) AS revenue
    FROM stores AS st
    JOIN sales AS s ON s.store_id = st.store_id
    GROUP BY st.store_id, st.store_name, st.state
),
compared AS (
    SELECT store_name, state, revenue,
           AVG(revenue) OVER (PARTITION BY state) AS state_average,
           COUNT(*) OVER (PARTITION BY state) AS stores_in_state
    FROM store_revenue
)
SELECT store_name, state, ROUND(revenue, 2) AS revenue, ROUND(state_average, 2) AS state_average
FROM compared
WHERE stores_in_state > 1 AND revenue > state_average
ORDER BY state, revenue DESC"""
