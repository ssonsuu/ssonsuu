"""Safe, exact arithmetic for question-local numeric placeholder mappings."""
from dataclasses import dataclass
from fractions import Fraction
import re
import ast
import string

TOKEN = re.compile(r'\d+(?:\.\d*)?|\.\d+|abs|[A-Za-z]|\*\*|[+*/^()\-]')

@dataclass(frozen=True)
class MappingExpression:
    tree: tuple
    dependencies: tuple

    def evaluate(self, resolve):
        def ev(node):
            op, *args = node
            if op == 'num':
                value = args[0]
            elif op == 'ref':
                value = Fraction(resolve(args[0]))
            elif op in ('neg', 'pos', 'abs'):
                a = ev(args[0])
                value = -a if op == 'neg' else abs(a) if op == 'abs' else a
            else:
                a, b = map(ev, args)
                if op == '+': value = a + b
                elif op == '-': value = a - b
                elif op == '*': value = a * b
                elif op == '/':
                    if not b: raise ValueError('分母為 0')
                    value = a / b
                elif op == '^':
                    if b.denominator != 1 or abs(b) > 100:
                        raise ValueError('指數必須為 -100 至 100 的整數')
                    if not a and b <= 0: raise ValueError('0 的非正整數次方未定義')
                    value = a ** int(b)
                else: raise ValueError('不支援的運算')
            if max(value.numerator.bit_length(), value.denominator.bit_length()) > 4096:
                raise ValueError('映射結果過大')
            return value
        return ev(self.tree)


def compile_mapping(source):
    # No eval or arbitrary code execution; AST is converted to a tiny arithmetic tree.
    if re.search(r'(?<=[\d.])\s+(?=[\d.])', source):
        raise ValueError('數字之間須有明確的運算符')
    source = re.sub(r'\s+', '', source)
    if not source or len(source) > 512:
        raise ValueError('映射公式不可空白或超過 512 字元')
    tokens = TOKEN.findall(source)
    if ''.join(tokens) != source:
        raise ValueError('映射公式含不支援的字元')
    def number(t): return bool(re.fullmatch(r'\d+(?:\.\d*)?|\.\d+', t))
    def letter(t): return len(t) == 1 and t in string.ascii_letters
    parts = []
    last = ''
    for token in tokens:
        # Implicit multiplication is valid for 2a or (a+1)(a-1), but
        # adjacent numeric tokens indicate a malformed numeric literal.
        if number(last) and number(token):
            raise ValueError('數字格式錯誤：數字之間須有明確的運算符')
        if (number(last) or letter(last) or last == ')') and (
                number(token) or letter(token) or token in ('(', 'abs')):
            parts.append('*')
        parts.append('**' if token == '^' else token)
        last = token
    code = ''.join(parts)
    deps = []
    ops = {ast.Add:'+', ast.Sub:'-', ast.Mult:'*', ast.Div:'/', ast.Pow:'^'}
    def convert(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return ('num', Fraction(ast.get_source_segment(code, node)))
        if isinstance(node, ast.Name) and letter(node.id) and node.id != 's':
            if node.id not in deps: deps.append(node.id)
            return ('ref', node.id)
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            return (ops[type(node.op)], convert(node.left), convert(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in (ast.UAdd, ast.USub):
            return ('neg' if isinstance(node.op, ast.USub) else 'pos', convert(node.operand))
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == 'abs' and len(node.args)==1 and not node.keywords):
            return ('abs', convert(node.args[0]))
        raise ValueError('映射公式僅支援數字、數字佔位符、+ - * / ^、括號與 abs()')
    try:
        tree = convert(ast.parse(code, mode='eval').body)
    except (SyntaxError, RecursionError, ZeroDivisionError, OverflowError) as e:
        raise ValueError('映射公式語法錯誤') from e
    return MappingExpression(tree, tuple(deps))


def validate_mappings(rows):
    done, active = set(), []
    def visit(symbol):
        if symbol in done: return
        if symbol in active:
            raise ValueError('循環映射：' + ' → '.join(active + [symbol]))
        active.append(symbol)
        for dep in rows[symbol][1].dependencies:
            if dep not in rows or rows[dep][0] not in ('number', 'fixed_number', 'mapped'):
                raise ValueError(f'{symbol} 的來源 {dep} 必須是已設定的數字、固定數字或固定映射')
            if rows[dep][0] == 'mapped':
                visit(dep)
        active.pop()
        done.add(symbol)
    for symbol, (kind, _) in rows.items():
        if kind == 'mapped': visit(symbol)
