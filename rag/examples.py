"""Example questions for the "Why RAG?" tab.

Retrieval ranks were checked against the index on 2026-12-01 (88 chunks,
all-MiniLM-L6-v2). Claude's answers vary a little from run to run.
"""

GROUPS = [
    {
        "title": "📄 Answers from your documents, with sources",
        "lead": "The answer comes from the guides, and every claim points to the passage it came from.",
        "examples": [
            {
                "question": "What hearing health features do the AirPods Pro have?",
                "notice": "The top passages are all from the AirPods guide, including its Health and Hearing "
                          "Features section. The answer cites [n], so you can open the passage and check it.",
                "k": 4,
            },
            {
                "question": "How long does the Apple Watch battery last?",
                "notice": "The guide gives different numbers per model (Series, SE, Ultra). The answer keeps "
                          "them apart instead of blending them into one figure.",
                "k": 4,
            },
        ],
    },
    {
        "title": "🔎 Meaning, not keywords",
        "lead": "Search by meaning finds passages that share no words with the question.",
        "examples": [
            {
                "question": "My earbuds die too fast. What can I do?",
                "notice": "The question never says AirPods or battery, yet all top passages come from the "
                          "AirPods guide. But its Battery Life section ranks 5th: with k = 4 it is missed, "
                          "with k = 8 it is found. Retrieval is good, not perfect.",
                "k": 4,
            },
            {
                "question": "Is my phone protected if I drop it in the pool?",
                "notice": "Rank 1 is the Apple Watch's water resistance (close, but the wrong product). The "
                          "iPhone FAQ's \"Are iPhones waterproof?\" is rank 2. Claude reads all the passages "
                          "and should use the iPhone one.",
                "k": 4,
            },
        ],
    },
    {
        "title": "🛑 Knowing when to say \"the guides don't say\"",
        "lead": "Grounding means refusing to answer from memory when the documents are silent.",
        "examples": [
            {
                "question": "How do I turn on hearing aid mode on AirPods Pro?",
                "notice": "The guide lists the hearing aid feature but never gives steps, so the honest answer "
                          "is \"The guides don't say.\" Without retrieval, the model gives confident steps from "
                          "its training data that nothing here backs up.",
                "k": 4,
            },
            {
                "question": "What is the price of the Pixel 8?",
                "notice": "No guide covers the Pixel. The price IS in a database (TechTracker: $699). Facts in "
                          "tables belong to SQL; meaning in text belongs to RAG.",
                "k": 4,
            },
            {
                "question": "Which is better for running, the Apple Watch or the Galaxy Watch?",
                "notice": "Every passage retrieved is from the Apple Watch guide; there is no Galaxy Watch "
                          "guide. A fair comparison is impossible from these documents, and the answer should say so.",
                "k": 4,
            },
        ],
    },
    {
        "title": "⚖️ Where it still needs you",
        "lead": "RAG is only as good as the documents and the question.",
        "examples": [
            {
                "question": "What does the warranty cover?",
                "notice": "Passages come from four different guides (watch, phone, earbuds, laptop). The "
                          "question is ambiguous: which product? A good answer separates them or asks.",
                "k": 4,
            },
            {
                "question": "What is the latest AirPods Pro model, and how much does it cost?",
                "notice": "RAG answers from the guide: AirPods Pro 3, $249. TechTracker's database lists AirPods "
                          "Pro 2nd Gen at $249. Documents and data drift apart, and RAG repeats whatever the "
                          "documents say. Someone has to keep the sources current.",
                "k": 4,
            },
        ],
    },
]
