"""Calcul arithmétique borné des cotes en millimètres ou degrés."""
import ast
import math
import operator

CHARS="0123456789.,+-*/()"
OPS={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv}


def dimension_value(text):
    text=text.strip().replace(",",".")
    if not text or len(text)>64 or any(c not in CHARS+" " for c in text):
        raise ValueError("Expression non valide")
    def read(node):
        if isinstance(node,ast.Constant) and type(node.value) in (float,int):
            return float(node.value)
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
            return (-1 if isinstance(node.op,ast.USub) else 1)*read(node.operand)
        if isinstance(node,ast.BinOp) and type(node.op) in OPS:
            return OPS[type(node.op)](read(node.left),read(node.right))
        raise ValueError("Opération non prise en charge")
    try:
        result=read(ast.parse(text,mode="eval").body)
    except (SyntaxError,ArithmeticError) as exc:
        raise ValueError("Expression incomplète ou division par zéro") from exc
    if not math.isfinite(result) or abs(result)>100000:
        raise ValueError("Valeur hors limites")
    return result
