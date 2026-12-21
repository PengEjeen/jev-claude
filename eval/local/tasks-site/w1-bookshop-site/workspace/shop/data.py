_ROWS = [
    (1, "Pride and Prejudice", "Jane Austen", "Classic", 899, 12, 4.6),
    (2, "Great Expectations", "Charles Dickens", "Classic", 1099, 8, 4.3),
    (3, "Moby-Dick", "Herman Melville", "Classic", 1250, 5, 4.7),
    (4, "Jane Eyre", "Charlotte Bronte", "Classic", 899, 9, 4.4),
    (5, "Frankenstein", "Mary Shelley", "Classic", 799, 3, 4.2),
    (6, "Dune", "Frank Herbert", "Science Fiction", 1499, 2, 4.5),
    (7, "Neuromancer", "William Gibson", "Science Fiction", 1199, 7, 4.8),
    (8, "I, Robot", "Isaac Asimov", "Science Fiction", 999, 10, 4.4),
    (9, "The Left Hand of Darkness", "Ursula K. Le Guin", "Science Fiction", 1299, 0, 4.5),
    (10, "Solaris", "Stanislaw Lem", "Science Fiction", 1099, 6, 4.1),
    (11, "The Hobbit", "J. R. R. Tolkien", "Fantasy", 1299, 15, 4.5),
    (12, "A Wizard of Earthsea", "Ursula K. Le Guin", "Fantasy", 999, 4, 4.7),
    (13, "The Name of the Wind", "Patrick Rothfuss", "Fantasy", 1599, 11, 4.4),
    (14, "Good Omens", "Terry Pratchett and Neil Gaiman", "Fantasy", 1199, 6, 4.3),
    (15, "Mistborn", "Brandon Sanderson", "Fantasy", 1399, 9, 4.5),
    (16, "The Hound of the Baskervilles", "Arthur Conan Doyle", "Mystery", 799, 14, 4.3),
    (17, "And Then There Were None", "Agatha Christie", "Mystery", 899, 13, 4.4),
    (18, "The Big Sleep", "Raymond Chandler", "Mystery", 1099, 5, 4.2),
    (19, "Gone Girl", "Gillian Flynn", "Mystery", 1199, 8, 3.9),
    (20, "The Name of the Rose", "Umberto Eco", "Mystery", 1399, 4, 4.4),
    (21, "Sapiens", "Yuval Noah Harari", "Non-fiction", 1499, 20, 4.5),
    (22, "The Selfish Gene", "Richard Dawkins", "Non-fiction", 1199, 6, 4.6),
    (23, "Silent Spring", "Rachel Carson", "Non-fiction", 999, 7, 4.2),
    (24, "Cosmos", "Carl Sagan", "Non-fiction", 1299, 10, 4.5),
    (25, "A Brief History of Time", "Stephen Hawking", "Non-fiction", 1099, 12, 4.1),
    (26, "ficciones", "Jorge Luis Borges", "Short Stories", 899, 4, 4.3),
    (27, "Dubliners", "James Joyce", "Short Stories", 799, 6, 4.0),
    (28, "Interpreter of Maladies", "Jhumpa Lahiri", "Short Stories", 1099, 9, 4.2),
    (29, "Collected Stories", "Alice Munro", "Short Stories", 1599, 3, 4.5),
    (30, "The Atlas of Forgotten Maps", "Edda Lindqvist", "Non-fiction", 125000, 1, 4.9),
]


def seed_books():
    return [
        {"id": i, "title": t, "author": a, "genre": g, "price_cents": p, "stock": s, "rating": r}
        for i, t, a, g, p, s, r in _ROWS
    ]
