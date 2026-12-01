"""Diagrams for the text-to-SQL app, written in Graphviz's DOT language.

Streamlit draws DOT text with st.graphviz_chart (in the browser; nothing to install).
"""
NAVY = "#354CA1"


def _record(text):
    """Escape the characters that have a meaning inside a Graphviz record label."""
    for ch in '\\{}|<>"':
        text = text.replace(ch, "\\" + ch)
    return text


def erd_dot(tables, links):
    """An entity-relationship diagram built from the database's own catalog.

    tables: {table: [(column, type, is_primary_key), ...]}
    links:  [(table, column, referenced_table, referenced_column), ...]
    Each table is a Graphviz "record": a header, then one field per column.
    """
    fk_columns = {(t, c) for t, c, _, _ in links}
    lines = [
        "digraph ERD {",
        "  rankdir=LR; bgcolor=transparent; nodesep=0.5; ranksep=1.1;",
        f'  node [shape=record, style=filled, fillcolor="#F3F5FA", color="{NAVY}", '
        'fontname="Helvetica", fontsize=11];',
        '  edge [color="#7A86B8", penwidth=1.3];',
    ]
    for table, cols in tables.items():
        fields = []
        for column, col_type, pk in cols:
            tag = "PK" if pk else ""
            if (table, column) in fk_columns:
                tag = (tag + " FK").strip()
            text = f"{tag + '  ' if tag else ''}{column} : {col_type}"
            fields.append(f"<{column}> {_record(text)}\\l")  # \l = left-align the line
        # In a left-to-right layout, fields without braces stack vertically.
        label = f"{table.upper()}|" + "|".join(fields)
        lines.append(f'  {table} [label="{label}"];')
    for table, column, ref_table, ref_column in links:
        # Crow's foot at the "many" side (the table holding the foreign key),
        # a bar at the "one" side (the table it points to).
        lines.append(
            f"  {table}:{column} -> {ref_table}:{ref_column} "
            "[dir=both, arrowtail=crow, arrowhead=tee];"
        )
    lines.append("}")
    return "\n".join(lines)


def pipeline_dot():
    """The path from a question to a result, with the three safety layers marked."""
    return f"""digraph pipeline {{
  rankdir=LR; bgcolor=transparent; nodesep=0.3;
  node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11,
        fillcolor="#F3F5FA", color="#C9CFE3"];
  edge [color="#7A86B8"];
  q [label="Your question\\n(plain English)"];
  p [label="Prompt\\nquestion + schema + rules"];
  llm [label="Claude\\nwrites a SELECT", fillcolor="{NAVY}", fontcolor="white", color="{NAVY}"];
  you [label="1. You review\\nand edit the SQL", fillcolor="#FFF4D6", color="#E5C46B"];
  chk [label="2. Code check\\none read-only SELECT", fillcolor="#FFF4D6", color="#E5C46B"];
  db [label="3. MySQL, read-only\\naccount", fillcolor="#FFF4D6", color="#E5C46B"];
  r [label="Results\\n(at most 500 rows)"];
  q -> p -> llm -> you -> chk -> db -> r;
}}"""
