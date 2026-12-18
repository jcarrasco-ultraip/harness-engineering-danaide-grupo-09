"""Sintaxis CommonMark y convenciones de criterios de los specs."""

import re

from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode

COMMONMARK = MarkdownIt("commonmark")
LISTAS = {"bullet_list", "ordered_list", "list_item"}
CRITERIO = re.compile(r"^[ \t]*(?:\*\*)?R(\d+)(?:\*\*|[ \t]*[.:)–—-])", re.M | re.I)


def documento(texto):
    return SyntaxTreeNode(COMMONMARK.parse(texto.removeprefix("\ufeff")))


def bloques_del_spec(nodos):
    """Recorre títulos y párrafos, incluidos los que están en listas."""
    for nodo in nodos:
        if nodo.type in {"heading", "paragraph"}:
            yield nodo
        elif nodo.type in LISTAS:
            yield from bloques_del_spec(nodo.children)


def texto_en_linea(bloque):
    """Proyecta el texto sin HTML, con énfasis y código reconocibles para las reglas del spec."""
    partes = []
    for token in bloque.children[0].token.children:
        if token.type == "text":
            partes.append(token.content)
        elif token.type in {"softbreak", "hardbreak"}:
            partes.append("\n")
        elif token.type in {"strong_open", "strong_close"}:
            partes.append("**")
        elif token.type == "code_inline":
            partes.append(f"{token.markup}{token.content}{token.markup}")
    return "".join(partes)


def criterios(bloques):
    """Extrae cada ID y su texto dentro del párrafo que CommonMark le asignó."""
    for bloque in bloques:
        if bloque.type == "paragraph":
            texto = texto_en_linea(bloque)
            coincidencias = list(CRITERIO.finditer(texto))
            for actual, siguiente in zip(coincidencias, [*coincidencias[1:], None]):
                fin = siguiente.start() if siguiente else len(texto)
                yield int(actual[1]), " ".join(texto[actual.start():fin].split())
