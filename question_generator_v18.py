import random
import sympy as sp
from sympy.polys.polyerrors import PolynomialError
import json
import re
import string
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from pathlib import Path
import shutil
import subprocess
import tempfile
import os
import sys
from fractions import Fraction
from dataclasses import dataclass
from app_version import VERSION
from mapping_expr import compile_mapping, validate_mappings
from update_core import user_data_dir, InstallLock
from update_ui import attach_updates
from number_domain import (parse_domain, probabilities, WeightedDomain, weighted_bag,
                           FUNCTIONS, DEFAULT_DISTRIBUTIONS)

FRACTIONS = sorted({Fraction(p, q) for p in range(1, 6)
                    for q in range(2, 6) if Fraction(p, q).denominator != 1})
Z = [i for i in range(-5, 6) if i]
DOMAINS = {
    '{-1}': [-1],
    '正整數 [1,5]': list(range(1, 6)),
    '正整數 [1,10]': list(range(1, 11)),
    '負整數 [-5,-1]': list(range(-5, 0)),
    '非零整數 [-5,5]': Z,
    '非零整數 [-10,10]': [i for i in range(-10, 11) if i],
    '正簡單分數': FRACTIONS,
    '正負簡單分數': sorted(FRACTIONS + [-f for f in FRACTIONS]),
    '整數與簡單分數': Z + FRACTIONS + [-f for f in FRACTIONS],
}

@dataclass
class Node:
    kind: str
    value: object = None
    left: object = None
    right: object = None

# 支援 = + - * / ^、隱含乘法、括號、大括號、\frac、\cdot、\times、\div。
TOKEN = re.compile(r'\\[A-Za-z]+|[A-Za-z]|\d+|[+\-*/^(){}=]')

class BalancedSampler:
    """One instance per question; independent shuffled bags per symbol."""
    def __init__(self, rng, targets=()):
        self.rng = rng
        self.targets = set(targets)
        self.bags = {}

    def choice(self, symbol, domain):
        weights = getattr(domain, "probabilities", None)
        if symbol not in self.targets:
            return self.rng.choices(domain, weights=weights, k=1)[0] if weights is not None else self.rng.choice(domain)
        values = tuple(dict.fromkeys(domain))
        if not values:
            raise ValueError('抽樣集合不得為空')
        key = (symbol, values, weights)
        bag = self.bags.setdefault(key, [])
        if not bag:
            bag.extend(weighted_bag(values, weights) if weights is not None else values)
            self.rng.shuffle(bag)
        return bag.pop()


def parse_targets(text):
    targets = re.sub(r'[\s,，]+', '', text)
    if any(c not in string.ascii_letters for c in targets):
        raise ValueError('均衡抽樣對象僅接受英文字母')
    return set(targets)


class Parser:
    def __init__(self, template, domain, algebra_placeholders='',
                 algebra_domain=('x', 'x^2', 'x^{-1}', '1'), rng=random, balanced_targets=(), symbol_domains=None):
        self.tokens = TOKEN.findall(re.sub(r'\s+', '', template))
        if ''.join(self.tokens) != re.sub(r'\s+', '', template):
            raise ValueError('模板含有不支援的符號')
        self.i = 0
        self.domain = domain
        self.symbol_domains = symbol_domains or {}
        self.fixed_values = {}  # reset for every Parser / question
        self.mapping_samples = {}  # (mapping owner, ordinary numeric source)
        self.algebra_placeholders = set(algebra_placeholders)
        self.algebra_domain = algebra_domain
        self.rng = rng
        self.sampler = BalancedSampler(rng, balanced_targets)
        if 's' in self.algebra_placeholders:
            raise ValueError('s 保留為隨機正負運算符')

    def peek(self):
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def take(self, expected=None):
        t = self.peek()
        if t is None or (expected is not None and t != expected):
            raise ValueError(f'模板語法錯誤：預期 {expected or "元素"}')
        self.i += 1
        return t

    def parse(self):
        n = self.expr()
        while self.peek() == '=':
            self.take('=')
            n = Node('eq', '=', n, self.expr())
        if self.peek() is not None:
            raise ValueError('模板有多餘符號')
        return n

    def expr(self):
        n = self.product()
        while self.peek() in ('+', '-', 's'):
            op = self.take()
            if op == 's':
                op = self.sampler.choice('s', ('+', '-'))
            n = Node('bin', op, n, self.product())
        return n

    def product(self):
        n = self.unary()
        while True:
            t = self.peek()
            if t in ('*', '/', r'\cdot', r'\times', r'\div'):
                n = Node('bin', self.take(), n, self.unary())
            elif t and t != 's' and (t in ('(', '{', r'\frac') or t.isalnum()):
                n = Node('bin', 'implicit', n, self.unary())
            else:
                return n

    def unary(self):
        if self.peek() in ('+', '-', 's'):
            op = self.take()
            if op == 's':
                op = self.sampler.choice('s', ('+', '-'))
            return Node('unary', op, self.unary())
        return self.power()

    def power(self):
        n = self.atom()
        if self.peek() == '^':
            self.take()
            n = Node('power', None, n, self.unary())
        return n

    def resolve_mapping_source(self, owner, symbol):
        """A mapping samples each ordinary numeric source once, privately.

        Direct occurrences of that symbol still use the normal sampler.
        Fixed and mapped sources retain their existing per-question sharing.
        """
        kind, spec = self.symbol_domains[symbol]
        if kind == 'number':
            key = (owner, symbol)
            if key not in self.mapping_samples:
                self.mapping_samples[key] = Fraction(self.sampler.choice(symbol, spec))
            return self.mapping_samples[key]
        return self.resolve_fixed(symbol)

    def resolve_fixed(self, symbol):
        if symbol not in self.fixed_values:
            kind, spec = self.symbol_domains[symbol]
            if kind == 'fixed_number':
                value = self.sampler.choice(symbol, spec)
            elif kind == 'mapped':
                try:
                    value = spec.evaluate(lambda dep: self.resolve_mapping_source(symbol, dep))
                except ValueError as e:
                    raise ValueError(f'固定映射 {symbol}：{e}') from e
            else:
                raise ValueError(f'{symbol} 不是固定數字或固定映射')
            self.fixed_values[symbol] = Fraction(value)
        return self.fixed_values[symbol]

    def atom(self):
        t = self.take()
        if t in ('(', '{'):
            n = self.expr()
            self.take(')' if t == '(' else '}')
            return Node('group' if t == '(' else 'brace', None, n)
        if t == r'\frac':
            self.take('{'); a = self.expr(); self.take('}')
            self.take('{'); b = self.expr(); self.take('}')
            return Node('frac', None, a, b)
        if t == 's':
            raise ValueError('s 必須搭配運算元')
        if t.isdigit():
            return Node('num', Fraction(t))
        if len(t) == 1 and t in string.ascii_letters:
            if t in self.symbol_domains:
                kind, values = self.symbol_domains[t]
                if kind in ("fixed_number", "mapped"):
                    return Node("num", self.resolve_fixed(t))
                v = self.sampler.choice(t, values)
                if kind == "number" or v == "1":
                    return Node("num", Fraction(v))
                return Node("alg", v)
            if t in self.algebra_placeholders:
                v = self.sampler.choice(t, self.algebra_domain)
                if v == '1':
                    return Node('num', Fraction(1))
                return Node('alg', v)
            return Node('num', Fraction(self.sampler.choice(t, self.domain)))
        raise ValueError(f'不支援的元素：{t}')


def number_latex(n):
    sign = '-' if n < 0 else ''
    n = abs(n)
    return sign + (str(n.numerator) if n.denominator == 1 else
                   rf'\frac{{{n.numerator}}}{{{n.denominator}}}')


def normalize_expression(node, probability=0.8, rng=random):
    """結構化標準化並輸出 LaTeX；每個可選位置獨立抽樣。"""
    if not 0 <= probability <= 1:
        raise ValueError('概率必須介於 0 和 1')

    def chance():
        return rng.random() < probability

    def render(n):
        k = n.kind
        if k == 'eq': return render(n.left) + '=' + render(n.right)
        if k == 'num': return number_latex(n.value)
        if k in ('var', 'alg'): return n.value
        if k == 'group': return '(' + render(n.left) + ')'
        if k == 'brace': return '(' + render(n.left) + ')'  # visible grouping outside exponents
        if k == 'unary':
            s = render(n.left)
            if n.value == '+' and chance():
                return s
            return n.value + ('(' + s + ')' if s.startswith(('-', '+')) else s)
        if k == 'frac':
            return rf'\frac{{{render(n.left)}}}{{{render(n.right)}}}'
        if k == 'power':
            base = render(n.left)
            if base.startswith(('-', '+')) or (n.left.kind == 'num' and n.left.value.denominator != 1) or (n.left.kind == 'alg' and '^' in base):
                base = '(' + base + ')'
            exponent = render(n.right.left if n.right.kind == 'brace' else n.right)
            return base + '^{' + exponent + '}'
        a, b, op = n.left, n.right, n.value
        # 數字係數乘以負一次方，直接整合成分式（可選）。
        reciprocal = b.kind == 'alg' and re.fullmatch(r'[A-Za-z]\^\{-1\}', b.value)
        if b.kind == 'power' and b.left.kind == 'var':
            e = b.right.left if b.right.kind == 'brace' else b.right
            if e.kind == 'unary' and e.value == '-' and e.left.kind == 'num' and e.left.value == 1:
                reciprocal = True
            if e.kind == 'num' and e.value == -1:
                reciprocal = True
        if op == 'implicit' and a.kind == 'num' and reciprocal:
            if chance():
                c = a.value
                v = b.value[0] if b.kind == 'alg' else b.left.value
                d = v if c.denominator == 1 else str(c.denominator) + v
                return ('-' if c < 0 else '') + rf'\frac{{{abs(c.numerator)}}}{{{d}}}'
        s, t = render(a), render(b)
        if op in ('+', '-'):
            if t.startswith('-'):
                if chance(): return s + ('-' if op == '+' else '+') + t[1:]
                return s + op + '(' + t + ')'
            if t.startswith('+'):
                return s + op + '(' + t + ')'
            return s + op + t
        # 係數 ±1，只有代數或括號因子才省略。
        symbolic = b.kind in ('var', 'alg', 'group', 'power', 'brace')
        if op == 'implicit' and a.kind == 'num' and abs(a.value) == 1 and symbolic and not reciprocal:
            if chance(): return ('-' if a.value < 0 else '') + t
        if op in ('implicit', '*', r'\cdot', r'\times') and b.kind == 'num' and b.value == 1:
            if chance(): return s
        # / 固定輸出分式，不受標準化概率影響。
        if op == '/':
            return rf'\frac{{{s}}}{{{t}}}'
        # 不可省略的乘號與負數括號。
        if t.startswith(('-', '+')): t = '(' + t + ')'
        if op == 'implicit':
            # 右側為數字、分數或分式時明確顯示乘號。
            op = r'\cdot ' if b.kind in ('num', 'frac') else ''
            # 左側為乘積時仍避免兩個數字連接。
            if b.kind == 'power' and b.left.kind == 'num': op = r'\cdot '
        elif op == '*': op = r'\times '
        else: op += ' '
        return s + op + t

    return render(node)


def question_key(question):
    """Compare displayed LaTeX, ignoring layout wrappers and whitespace."""
    expr = question.strip()
    if expr.startswith('$$') and expr.endswith('$$'):
        expr = expr[2:-2]
    prefix = r'\makebox[\linewidth][l]{$\displaystyle '
    if expr.startswith(prefix) and expr.endswith('$}'):
        expr = expr[len(prefix):-2]
    return re.sub(r'\s+', '', expr)


def collect_questions(count, candidate, *, unique=False, existing=(), key=question_key):
    if not 1 <= count <= 10000:
        raise ValueError('題數須介於 1 與 10000')
    seen = {question_key(q) for q in existing} if unique else set()
    result = []
    failures = 0
    while len(result) < count:
        item = candidate()
        if unique:
            signature = key(item)
            if signature in seen:
                failures += 1
                if failures >= 1000:
                    raise ValueError(f'無法產生 {count} 道不同題目：已找到 {len(result)} 道新題，'
                                     '連續 1000 次抽樣重複。請擴大數字域或減少題數；本次不新增題目。')
                continue
            seen.add(signature)
            failures = 0
        result.append(item)
    return result


def generate_questions(count, domain, template, probability=0.8,
                       algebra_placeholders='', algebra_domain=('x', 'x^2', 'x^{-1}', '1'), rng=random,
                       balanced_targets=(), symbol_domains=None, *, unique=False, existing=(), with_nodes=False):
    if count <= 0 or not domain:
        raise ValueError('題數與數字定義域不得為空')
    def candidate():
        node = Parser(template, domain, algebra_placeholders, algebra_domain, rng, balanced_targets, symbol_domains).parse()
        question = r'$$\makebox[\linewidth][l]{$\displaystyle ' + normalize_expression(node, probability, rng) + '$}$$'
        return question, node
    records = collect_questions(count, candidate, unique=unique, existing=existing,
                                key=lambda pair: question_key(pair[0]))
    return records if with_nodes else '\n'.join(q for q, _ in records)



# PDF 排版設定（單位 cm，字體單位 pt）
PDF_LAYOUT = {
    'paper': 'B4', 'direction': 'portrait', 'font_size': 12,
    'columns': 2,
    'margin_cm': {'top': 1.27, 'bottom': 1.27, 'left': 1.27, 'right': 1.27},
    'question_gap_cm': 4, 'questions_per_page': 16,
    'column_line': True, 'question_number': False,
    'alignment': 'left', 'right_column_offset_cm': 1.0, 'title': '',
}


def context_latex(text):
    """Plain-text header: never interpret input as TeX commands."""
    replacements = {
        '\\': r'\textbackslash{}', '{': r'\{', '}': r'\}', '$': r'\$',
        '&': r'\&', '#': r'\#', '%': r'\%', '_': r'\_',
        '^': r'\textasciicircum{}', '~': r'\textasciitilde{}',
        '<': r'\textless{}', '>': r'\textgreater{}', '|': r'\textbar{}',
    }
    # Preserve manually inserted spaces and tabs, including line indentation.
    text = ''.join(' ' if c.isspace() and c != '\t' else c for c in text.expandtabs(4))
    parts = re.split(r'( +)', text)
    result = []
    for i, part in enumerate(parts):
        if part and part.isspace():
            result.append(' ' if part == ' ' and i > 0 and i < len(parts)-1
                          and parts[i-1] and parts[i+1] else r'\ ' * len(part))
        else:
            result.append(''.join(replacements.get(c, c) for c in part))
    return ''.join(result)


def context_lines(context, min_lines=0):
    """Return physical lines; preserve intentional empty rows and never silently truncate."""
    try:
        minimum = int(min_lines)
    except (TypeError, ValueError):
        raise ValueError('Context 預留行數須介於 0 至 3') from None
    if not 0 <= minimum <= 3:
        raise ValueError('Context 預留行數須介於 0 至 3')
    context = context.replace('\r\n', '\n').replace('\r', '\n')
    lines = context.split('\n') if context.strip() or '\n' in context else []
    if len(lines) > 3:
        raise ValueError('Context 最多三行，請刪除多餘行。')
    return lines + [''] * max(0, minimum-len(lines))


def context_needs_unicode(context):
    return not context.strip().isascii() and bool(context.strip())


def latex_document(text, layout=None, *, context='', answers=None, context_min_lines=0):
    """每頁題數上限，左右欄依序排列；question_gap_cm 為題目起始位置間距。"""
    cfg = PDF_LAYOUT if layout is None else layout
    m = cfg['margin_cm']
    offset = float(cfg['right_column_offset_cm'])
    gap = float(cfg['question_gap_cm'])
    per_page = int(cfg['questions_per_page'])
    cols = int(cfg['columns'])
    if cols not in (1, 2) or per_page < 1 or gap < 0 or offset < 0:
        raise ValueError('排版參數不合法')
    questions = []
    for line in text.strip().splitlines():
        line = line.strip()
        if not line:
            continue
        if not (line.startswith('$$') and line.endswith('$$')):
            raise ValueError('每題須為獨立一行的 $$...$$ 格式')
        expr = line[2:-2]
        prefix = r'\makebox[\linewidth][l]{$\displaystyle '
        if expr.startswith(prefix) and expr.endswith('$}'):
            expr = expr[len(prefix):-2]
        questions.append(expr)
    if not questions:
        raise ValueError('請先生成題目')
    if answers is not None:
        answers = list(answers)
        if len(answers) != len(questions) or any(not isinstance(a, str) or not a.strip() for a in answers):
            raise ValueError('答案數量必須與題目數量一致，請重新生成題目。')
    paper = cfg['paper'].lower() + 'paper'
    orientation = ',landscape' if cfg['direction'] == 'landscape' else ''
    font = float(cfg['font_size'])
    if font <= 0:
        raise ValueError('字體大小必須大於零')
    lines = context_lines(context, context_min_lines)
    unicode_context = context_needs_unicode(context)
    preamble = [
        r'\documentclass[12pt]{article}',
        rf'\usepackage[{paper}{orientation},top={m["top"]}cm,bottom={m["bottom"]}cm,left={m["left"]}cm,right={m["right"]}cm]{{geometry}}',
        r'\usepackage{amsmath,amssymb}', r'\pagestyle{empty}',
        r'\setlength{\parindent}{0pt}', r'\setlength{\parskip}{0pt}',
        r'\newlength{\halfwidth}', r'\newlength{\rightwidth}',
    ]
    if unicode_context:
        preamble.extend([
            r'\usepackage{fontspec}',
            r'\IfFontExistsTF{Noto Sans CJK TC}{\newfontfamily\contextfont{Noto Sans CJK TC}}{%',
            r'\IfFontExistsTF{Microsoft JhengHei}{\newfontfamily\contextfont{Microsoft JhengHei}}{%',
            r'\IfFontExistsTF{PMingLiU}{\newfontfamily\contextfont{PMingLiU}}{%',
            r'\PackageError{MathGenerator}{Install a Traditional Chinese font (Microsoft JhengHei or Noto Sans CJK TC)}{}}}}',
        ])
    if answers is not None:
        preamble.extend([r'\usepackage{graphicx}', r'\newsavebox{\answerrow}'])
    if lines:
        preamble.extend([r'\newsavebox{\worksheetcontext}', r'\newsavebox{\contextrow}', r'\newlength{\questionareaheight}'])
    preamble.extend([
        r'\begin{document}',
        rf'\fontsize{{{font:g}}}{{{font*1.2:g}}}\selectfont',
        r'\setlength{\halfwidth}{.5\textwidth}',
        rf'\setlength{{\rightwidth}}{{\dimexpr\halfwidth-{offset:g}cm\relax}}',
    ])
    body = []
    if lines:
        context_font = r'\contextfont' if unicode_context else r'\normalfont'
        body.extend([
            r'\sbox{\worksheetcontext}{\parbox[t]{\textwidth}{%',
            r'\raggedright\fontsize{12}{14.4}\selectfont' + context_font,
            r'\offinterlineskip',
        ])
        for line in lines:
            body.extend([
                r'\sbox{\contextrow}{\strut '+context_latex(line)+'}',
                r'\ifdim\wd\contextrow>\textwidth',
                r'\PackageError{MathGenerator}{Context line is wider than the page}{}',
                r'\fi',
                r'\noindent\usebox{\contextrow}\par',
            ])
        body.extend([
            r'}}',
            r'\ifdim\dimexpr\ht\worksheetcontext+\dp\worksheetcontext\relax>2cm',
            r'\PackageError{MathGenerator}{Context is too long; please shorten it to fit within 2 cm}{}',
            r'\fi',
        ])
    per_col = (per_page + cols - 1) // cols
    align = {'left': r'\raggedright', 'center': r'\centering', 'right': r'\raggedleft'}[cfg['alignment']]
    def append_page(start, page, is_answer=False):
        if cfg['title']:
            title=r'\textbf{' + cfg['title'] + '}'
            if is_answer: title=r'\phantom{'+title+'}'
            body.append(r'\noindent'+title+r'\par\medskip')
        if lines:
            body.append(r'\setlength{\questionareaheight}{\textheight}')
            if start == 0:
                header=r'\usebox{\worksheetcontext}'
                if is_answer:
                    # Reserve exactly the same header height; no question text on back.
                    header=r'\phantom{'+header+'}'
                body.extend([
                    r'\noindent'+header+r'\par\nointerlineskip\vspace{0.4cm}',
                    r'\setlength{\questionareaheight}{\dimexpr\textheight-\ht\worksheetcontext-\dp\worksheetcontext-0.4cm\relax}',
                ])
        body.append(r'\noindent')
        for col in range(cols):
            if col:
                if cfg['column_line']:
                    height = r'\questionareaheight' if lines else r'\textheight'
                    body.append(r'\makebox[0pt][c]{\raisebox{0pt}[0pt][0pt]{\rule[-' + height + r']{0.4pt}{' + height + r'}}}%')
                body.append(rf'\hspace*{{{offset:g}cm}}%')
            width = r'\textwidth' if cols == 1 else (r'\halfwidth' if col == 0 else r'\rightwidth')
            body.extend([rf'\begin{{minipage}}[t]{{{width}}}', r'\vspace{0pt}', r'\offinterlineskip', align])
            # Both faces use the same reading order: left column, then right.
            source_col = col
            items = page[source_col*per_col:(source_col+1)*per_col]
            if not items:
                # An empty TeX minipage may collapse to zero width. Reserve
                # the full column, notably on a partial answer back.
                body.append(r'\noindent\makebox[\linewidth][l]{}\par')
            for i, expr in enumerate(items):
                number=(0 if is_answer else start)+source_col*per_col+i+1
                label = f'{number}. ' if cfg['question_number'] or is_answer else ''
                if is_answer:
                    row=(r'\sbox{\answerrow}{'+label+r'$\displaystyle\underline{'+expr+r'}$}'
                         r'\noindent\ifdim\wd\answerrow>\linewidth'
                         r'\resizebox{\linewidth}{!}{\usebox{\answerrow}}'
                         r'\else\usebox{\answerrow}\fi\par')
                else:
                    row = r'\noindent ' + label + r'$\displaystyle ' + expr + r'$\par'
                if i != len(items)-1 and gap > 0:
                    body.extend([rf'\vbox to {gap:g}cm{{%', r'\vskip0pt', row, r'\vfil}'])
                else:
                    body.extend([r'\vbox{', r'\vskip0pt', row, r'}'])
            body.append(r'\end{minipage}%')
        body.append(r'\par')
    for start in range(0, len(questions), per_page):
        if start:
            body.append(r'\newpage')
        append_page(start, questions[start:start+per_page])
        if answers is not None:
            body.append(r'\newpage')
            append_page(start, answers[start:start+per_page], is_answer=True)
    return '\n'.join(preamble + body + [r'\end{document}', ''])


def export_pdf(text, destination, *, context='', answers=None, context_min_lines=0):
    """ASCII Context 使用 pdfLaTeX，Unicode Context 使用 XeLaTeX。"""
    source = latex_document(text, context=context, answers=answers, context_min_lines=context_min_lines)
    engine_name = 'xelatex' if context_needs_unicode(context) else 'pdflatex'
    engine = shutil.which(engine_name)
    if not engine:
        raise RuntimeError(f'找不到 {engine_name}。請安裝 MiKTeX 或 TeX Live，並確認 PATH。')
    destination = Path(destination).resolve()
    with tempfile.TemporaryDirectory(prefix='math_questions_') as tmp:
        work = Path(tmp)
        (work / 'questions.tex').write_text(source, encoding='utf-8')
        result = subprocess.run(
            [engine, '-interaction=nonstopmode', '-halt-on-error',
             '-no-shell-escape', 'questions.tex'],
            cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding='utf-8', errors='replace', timeout=120,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
        )
        pdf = work / 'questions.pdf'
        if result.returncode or not pdf.is_file():
            if 'Context is too long' in result.stdout or 'Context line is wider than the page' in result.stdout:
                raise ValueError('Context 某一行過長，請縮短文字或手動換到下一行（最多三行）。')
            raise RuntimeError('LaTeX 編譯失敗：\n' + result.stdout[-3500:])
        shutil.copyfile(pdf, destination)
    return destination


def preview_pdf(text, *, context='', answers=None, context_min_lines=0):
    """編譯目前結果並以系統預設 PDF 閱讀器開啟，不重新抽樣。"""
    # 每次使用獨立檔案，避免 Windows PDF 閱讀器鎖定舊檔。
    folder = Path(tempfile.mkdtemp(prefix='math_preview_'))
    try:
        pdf = export_pdf(text, folder / 'preview.pdf', context=context, answers=answers, context_min_lines=context_min_lines)
        if os.name == 'nt':
            os.startfile(str(pdf))
        else:
            subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', str(pdf)])
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return pdf


# 設定記憶：EXE 使用 AppData，開發模式沿用專案資料夾。
BASE_DIR = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent
DATA_DIR = user_data_dir(BASE_DIR, getattr(sys, 'frozen', False))
SETTINGS_PATH = DATA_DIR / 'question_generator_settings.json'
DEFAULT_SETTINGS = {
    'context': '',
    'context_min_lines': '0',
    'answer_back': '1',
    'count': '20',
    'domain': '非零整數 [-5,5]',
    'algebra': 'x',
    'pool': 'x',
    'template': 'a(ax+a)+ax',
    'probability': '0.8',
    'random_mode': '真隨機',
    'seed': '',
    'balanced_targets': '',
    'symbol_table': '',
    'generator_mode': 'main mode',
    'expansion_output': '展開式',
    'domain_library': '{}',
    'distribution_library': '{}',
}


def table_rows(settings):
    raw = settings.get('symbol_table', '')
    if raw:
        rows = json.loads(raw)
        if not isinstance(rows, dict):
            raise ValueError('佔位符表格格式錯誤')
        return rows
    rows = {'*': ['number', settings.get('domain', DEFAULT_SETTINGS['domain'])]}
    for symbol in settings.get('algebra', 'x'):
        if symbol in string.ascii_letters and symbol != 's':
            rows[symbol] = ['algebra', settings.get('pool', 'x')]
    return rows


CUSTOM_SINGLE = '自訂單一數字'
KIND_LABELS = {'number': '數字', 'fixed_number': '固定數字（單題）', 'algebra': '代數', 'mapped': '固定映射'}
LABEL_KINDS = {label: key for key, label in KIND_LABELS.items()}


def single_number_spec(text):
    """Validate and serialize one exact rational number."""
    try:
        return str(Fraction(text.strip()))
    except (ValueError, ZeroDivisionError):
        raise ValueError('請輸入單一有效數字，例如 -3、0、1/2 或 0.25') from None


def domain_library(settings):
    return json.loads(settings.get('domain_library', '{}'))


def distribution_library(settings):
    return dict(DEFAULT_DISTRIBUTIONS, **json.loads(settings.get('distribution_library', '{}')))


def domain_values(spec, library=None):
    spec = (library or {}).get(spec, spec)
    if spec in DOMAINS: return tuple(DOMAINS[spec])
    if any(c in spec for c in '[]{}()|&∪∩∖\\'):
        return parse_domain(spec)
    # Legacy comma-separated rational domains remain supported.
    return tuple(dict.fromkeys(Fraction(v.strip()) for v in spec.replace('，', ',').split(',') if v.strip()))


def compile_table(rows, settings=None):
    settings = settings or {}
    domains = domain_library(settings)
    distributions = distribution_library(settings)
    result = {}
    for symbol, row in rows.items():
        kind, spec = row[:2]
        dist = row[2] if len(row)>2 else 'uniform' 
        if symbol != '*' and (len(symbol) != 1 or symbol not in string.ascii_letters or symbol == 's'):
            raise ValueError('佔位符必須是單一英文字母，s 為保留符號')
        if kind == 'mapped' and symbol != '*':
            try:
                result[symbol] = (kind, compile_mapping(spec))
            except ValueError as e:
                raise ValueError(f'固定映射 {symbol}：{e}') from e
            continue
        if kind == 'number' or (kind == 'fixed_number' and symbol != '*'):
            values = domain_values(spec, domains)
            if dist not in distributions: raise ValueError('找不到 Distribution：'+dist)
            config = distributions[dist]
            if config.get('type') != 'uniform': values = WeightedDomain(values, config)
        elif kind == 'algebra' and symbol != '*':
            values = tuple(re.sub(r'\^([-+]?\d+)', r'^{\1}', v.strip()) for v in spec.replace('，', ',').split(',') if v.strip())
            if any(not re.fullmatch(r'1|[A-Za-z](?:\^\{[-+]?\d+\})?', v) for v in values):
                raise ValueError('代數集合限單字母、整數次方或 1')
        else:
            raise ValueError('未知類型或預設列不是數字類型')
        if not values:
            raise ValueError('集合不得為空')
        result[symbol] = (kind, values if isinstance(values, WeightedDomain) else tuple(dict.fromkeys(values)))
    if '*' not in result:
        result['*'] = ('number', tuple(DOMAINS[DEFAULT_SETTINGS['domain']]))
    validate_mappings(result)
    return result


def load_settings(path=None):
    path = SETTINGS_PATH if path is None else Path(path)
    settings = DEFAULT_SETTINGS.copy()
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if isinstance(data, dict):
            for key in settings:
                if isinstance(data.get(key), str):
                    settings[key] = data[key]
        if settings['random_mode'] not in ('真隨機', '偽隨機'):
            settings['random_mode'] = DEFAULT_SETTINGS['random_mode']
        if settings['domain'] not in DOMAINS:
            settings['domain'] = DEFAULT_SETTINGS['domain']
    except (OSError, ValueError):
        pass
    return settings


def save_settings(settings, path=None):
    path = SETTINGS_PATH if path is None else Path(path)
    data = {key: str(settings.get(key, default))
            for key, default in DEFAULT_SETTINGS.items()}
    # 原子替換，避免寫入中斷破壞原設定。
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                     dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump(data, f, ensure_ascii=False, indent=4)
        except Exception:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


PRESETS_PATH = SETTINGS_PATH.with_name('question_generator_presets.json')


def load_presets(path=None):
    path = PRESETS_PATH if path is None else Path(path)
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict) or any(not isinstance(v, dict) for v in data.values()):
        raise ValueError('Preset 設定檔格式錯誤')
    return {name: {k: str(v.get(k, default)) for k, default in DEFAULT_SETTINGS.items()}
            for name, v in data.items()}


def save_presets(presets, path=None):
    path = PRESETS_PATH if path is None else Path(path)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump(presets, f, ensure_ascii=False, indent=4)
        except Exception:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def make_rng(mode, seed=''):
    """Seed controls reproducibility independently of sampling mode."""
    if mode not in ('真隨機', '偽隨機'):
        raise ValueError('未知的隨機模式')
    if not str(seed).strip():
        return random.SystemRandom()
    try:
        return random.Random(int(seed))
    except ValueError:
        raise ValueError('Seed 必須為整數或留空') from None


QUESTION_PRESETS_PATH = SETTINGS_PATH.with_name('question_generator_question_presets.json')


def to_sympy(node):
    k = node.kind
    if k == 'num':
        v = Fraction(node.value)
        return sp.Rational(v.numerator, v.denominator)
    if k in ('alg', 'var'):
        m = re.fullmatch(r'([A-Za-z])(?:\^\{([-+]?\d+)\})?', node.value)
        if not m:
            raise ValueError('不支援的代數元素：' + node.value)
        return sp.Symbol(m[1]) ** int(m[2] or 1)
    if k in ('group', 'brace'):
        return to_sympy(node.left)
    if k == 'unary':
        v = to_sympy(node.left)
        return -v if node.value == '-' else v
    a, b = to_sympy(node.left), to_sympy(node.right)
    if k == 'power':
        if not b.is_Integer or abs(b) > 30:
            raise ValueError('展開僅支援絕對值不超過 30 的整數指數')
        if a == 0 and b <= 0:
            raise ValueError('零的非正次方未定義')
        return a ** b
    if k == 'frac' or node.value in ('/', r'\div'):
        if b == 0:
            raise ValueError('分母不可為零')
        return a / b
    if k == 'bin':
        if node.value == '+': return a + b
        if node.value == '-': return a - b
        if node.value in ('implicit', '*', r'\cdot', r'\times'): return a * b
    raise ValueError('不支援的運算')


def answer_latex(node):
    """Evaluate the actual sampled AST, without parsing rendered TeX or consuming RNG.
    Keep original denominator restrictions even when SymPy cancels terms.
    Equations in one unknown are solved over the reals; multi-variable
    equations are reduced to equivalent relations instead of inventing a target.
    """
    symbols, exclusions, nonnegative, positive = set(), [], [], []
    def value(n):
        k = n.kind
        if k == 'num':
            f = Fraction(n.value)
            return sp.Rational(f.numerator, f.denominator)
        if k in ('alg', 'var'):
            m = re.fullmatch(r'([A-Za-z])(?:\^\{([-+]?\d+)\})?', n.value)
            if not m:
                raise ValueError('Unsupported algebra element')
            x = sp.Symbol(m[1], real=True)
            symbols.add(x)
            exponent = int(m[2] or 1)
            if abs(exponent) > 1000:
                raise ValueError('Exponent too large')
            if exponent <= 0:
                exclusions.append(x)
            return x ** exponent
        if k in ('group', 'brace'):
            return value(n.left)
        if k == 'unary':
            a = value(n.left)
            return -a if n.value == '-' else a
        a, b = value(n.left), value(n.right)
        if k == 'power':
            if b.is_real is False:
                raise ZeroDivisionError
            if a.is_zero is True:
                # Preserve the original domain before SymPy simplifies 0**b.
                # In this generator 0**0 and negative powers of zero are undefined.
                if b.is_nonpositive is True:
                    raise ZeroDivisionError
                if b.is_positive is not True:
                    if not b.free_symbols:
                        raise ValueError('Cannot determine the sign of the exponent')
                    positive.append(b)
                return sp.S.Zero
            if not b.is_Rational:
                # Positive real bases admit real exponents. For other bases,
                # a variable exponent may have a non-interval real domain
                # (e.g. negative bases at rational exponents). Do not invent
                # a domain or allow cancellation to imply all real numbers.
                if a.is_positive is not True:
                    if b.is_irrational is True and not b.free_symbols:
                        if a.is_negative is True:
                            raise ZeroDivisionError
                        if b.is_positive is True:
                            nonnegative.append(a)
                        elif b.is_negative is True:
                            positive.append(a)
                        else:
                            raise ValueError('Cannot determine the sign of the exponent')
                    else:
                        raise ValueError('Cannot determine the real domain of a variable exponent')
            if b.is_nonpositive:
                exclusions.append(a)
            if b.is_Rational and b.q % 2 == 0:
                if a.is_negative:
                    raise ZeroDivisionError
                nonnegative.append(a)
            if b.is_Rational and (abs(b.p) > 1000 or b.q > 1000):
                raise ValueError('Exponent too large')
            if a.free_symbols and b.is_Integer and abs(b) > 30:
                # Keep large symbolic powers compact instead of expanding them.
                return sp.Pow(a, b, evaluate=False)
            if a.is_negative and b.is_Rational and b.q % 2 == 1 and b.q != 1:
                return sp.real_root(a,b.q)**b.p
            return a ** b
        if k == 'frac' or n.value in ('/', r'\div'):
            if b == 0 or b.is_zero is True:
                raise ZeroDivisionError
            exclusions.append(b)
            return a / b
        if k == 'bin':
            if n.value == '+': return a+b
            if n.value == '-': return a-b
            if n.value in ('implicit','*',r'\cdot',r'\times'): return a*b
        raise ValueError('Unsupported operation')
    def sides(n):
        return sides(n.left) + sides(n.right) if n.kind == 'eq' else [value(n)]
    def reduced(v):
        if v.has(sp.zoo, sp.nan, sp.oo, -sp.oo):
            raise ZeroDivisionError
        # Avoid huge expansion of high-degree powers or symbolic exponents.
        if any(p.exp.is_Integer and abs(p.exp)>30 and p.base.free_symbols
               for p in v.atoms(sp.Pow)):
            return v
        return sp.cancel(v) if v.free_symbols and v.is_rational_function(*sorted(v.free_symbols, key=str)) else sp.expand(v)
    def tex(v):
        return sp.latex(v, order='lex')
    try:
        terms = sides(node)
        if any(v.has(sp.zoo, sp.nan, sp.oo, -sp.oo) or v.is_real is False for v in terms):
            raise ZeroDivisionError
        variables = sorted(symbols, key=str)
        restrictions = list(dict.fromkeys(v for v in exclusions if v.free_symbols))
        root_restrictions = list(dict.fromkeys(v for v in nonnegative if v.free_symbols))
        positive_restrictions = list(dict.fromkeys(v for v in positive if v.free_symbols))
        if node.kind == 'eq':
            differences = [reduced(a-b) for a,b in zip(terms,terms[1:])]
            if not variables:
                return r'\text{True}' if all(v==0 for v in differences) else r'\text{False}'
            if len(variables)==1:
                x=variables[0]
                domain=sp.S.Reals
                for den in restrictions:
                    domain=domain-sp.solveset(den,x,domain=sp.S.Reals)
                for base in root_restrictions:
                    domain=sp.Intersection(domain, sp.solve_univariate_inequality(base>=0,x,relational=False))
                for base in positive_restrictions:
                    domain=sp.Intersection(domain, sp.solve_univariate_inequality(base>0,x,relational=False))
                solutions=domain
                for diff in differences:
                    if diff==0: continue
                    if not diff.has(x):
                        solutions=sp.S.EmptySet
                        break
                    solutions=sp.Intersection(solutions, sp.solveset(diff,x,domain=sp.S.Reals))
                if solutions == sp.S.EmptySet:
                    return r'\varnothing'
                if isinstance(solutions,sp.FiniteSet) and len(solutions)==1:
                    return tex(x)+'='+tex(next(iter(solutions)))
                return tex(x)+r'\in '+tex(solutions)
            result='='.join(tex(reduced(v)) for v in terms)
        else:
            result=tex(reduced(terms[0]))
        conditions=([tex(v)+r'\ne 0' for v in restrictions]
                    +[tex(v)+r'\ge 0' for v in root_restrictions]
                    +[tex(v)+r'>0' for v in positive_restrictions])
        if conditions:
            result+=r'\quad ('+r',\;'.join(conditions)+')'
        return result
    except ZeroDivisionError:
        return r'\text{Undefined}'
    except (ValueError, TypeError, NotImplementedError, OverflowError, RecursionError, PolynomialError):
        return r'\text{Unable to evaluate}'


COMPLETION_MODE = '配方法'
GENERATOR_MODES = ('main mode', 'expansion', COMPLETION_MODE)
COMPLETION_MAX_DEGREE = 30


@dataclass(frozen=True)
class CompletedPolynomial:
    """a*(x-h)^degree + linear*(x-h) + constant, with exact coefficients."""
    variable: str
    degree: int
    leading: object
    shift: object
    linear: object
    constant: object

    def latex(self):
        def rational_latex(value):
            return number_latex(Fraction(int(value.p), int(value.q)))
        shifted = self.variable
        if self.shift:
            sign = '-' if self.shift > 0 else '+'
            shifted = r'\left(' + shifted + sign + rational_latex(abs(self.shift)) + r'\right)'
        parts = []
        def term(coefficient, factor=''):
            if coefficient == 0:
                return
            sign = '-' if coefficient < 0 else '+' if parts else ''
            magnitude = abs(coefficient)
            prefix = '' if factor and magnitude == 1 else rational_latex(magnitude)
            parts.append(sign + prefix + factor)
        term(self.leading, shifted + '^{' + str(self.degree) + '}')
        if self.degree == 3:
            term(self.linear, shifted)
        term(self.constant)
        return ''.join(parts)


def complete_polynomial(node):
    """Convert one sampled AST to a genuine univariate polynomial over QQ.

    Reject variable denominators before cancellation (domain holes), and
    bound intermediate degrees so unsupported templates cannot expand without limit.
    """
    t = sp.Dummy('completion')
    variables = set()
    def poly(value):
        return sp.Poly(value, t, domain=sp.QQ)
    def degree(p):
        return 0 if p.is_zero else int(p.degree())
    def bound(n):
        if n > COMPLETION_MAX_DEGREE:
            raise ValueError(f'配方法中間多項式次數不可超過 {COMPLETION_MAX_DEGREE}')
    def value(n):
        k = n.kind
        if k == 'eq':
            raise ValueError('配方法只接受多項式，不接受等號')
        if k == 'num':
            v = Fraction(n.value)
            return poly(sp.Rational(v.numerator, v.denominator))
        if k in ('alg', 'var'):
            m = re.fullmatch(r'([A-Za-z])(?:\^\{([-+]?\d+)\})?', n.value)
            if not m:
                raise ValueError('配方法僅支援單字母變數與整數次方')
            variables.add(m[1])
            if len(variables) > 1:
                raise ValueError('配方法僅支援一元多項式')
            exponent = int(m[2]) if m[2] is not None else 1
            if exponent < 0:
                raise ValueError('配方法不接受變數的負次方')
            bound(exponent)
            return poly(t ** exponent)
        if k in ('group', 'brace'):
            return value(n.left)
        if k == 'unary':
            a = value(n.left)
            return -a if n.value == '-' else a
        a, b = value(n.left), value(n.right)
        if k == 'power':
            exponent = b.nth(0)
            if degree(b) or not exponent.is_Integer or abs(exponent) > 30:
                raise ValueError('配方法指數必須為絕對值不超過 30 的固定整數')
            exponent = int(exponent)
            if a.is_zero and exponent <= 0:
                raise ValueError('零的非正次方未定義')
            if exponent < 0:
                if degree(a):
                    raise ValueError('配方法不接受變數的負次方')
                return poly(a.nth(0) ** exponent)
            bound(degree(a) * exponent)
            return a ** exponent
        if k == 'frac' or n.value in ('/', r'\div'):
            if b.is_zero:
                raise ValueError('配方法分母不可為零')
            if degree(b):
                raise ValueError('配方法不接受含變數的分母')
            return a.mul_ground(1 / b.nth(0))
        if k == 'bin':
            if n.value == '+':
                return a + b
            if n.value == '-':
                return a - b
            if n.value in ('implicit', '*', r'\cdot', r'\times'):
                bound(degree(a) + degree(b))
                return a * b
        raise ValueError('配方法不支援此運算')
    p = value(node)
    n = degree(p)
    if len(variables) != 1 or n not in (2, 3):
        raise ValueError('配方法展開化簡後必須為一元二次或三次多項式；請檢查模板與係數集合')
    a = p.nth(n)
    h = -p.nth(n - 1) / (n * a)
    linear = p.diff().eval(h) if n == 3 else sp.S.Zero
    return CompletedPolynomial(next(iter(variables)), n, a, h, linear, p.eval(h))


def generate_completion(settings, *, existing=()):
    count = int(settings['count'])
    p = float(settings['probability'])
    if not 0 <= p <= 1:
        raise ValueError('標準化概率須介於 0 與 1')
    mapping = compile_table(table_rows(settings), settings)
    fallback = mapping.pop('*')[1]
    rng = make_rng(settings['random_mode'], settings['seed'])
    unique = settings['random_mode'] == '偽隨機'
    targets = parse_targets(settings['balanced_targets']) if unique else ()
    def candidate():
        node = Parser(settings['template'], fallback, rng=rng,
                      balanced_targets=targets, symbol_domains=mapping).parse()
        answer = complete_polynomial(node).latex()
        original = normalize_expression(node, p, rng)
        return '$$' + original + '$$', answer
    return collect_questions(count, candidate, unique=unique, existing=existing,
                             key=lambda pair: question_key(pair[0]))


def expansion_line(pair, output):
    a, b = pair
    return '$$' + (b if output == '展開式' else a if output == '原式' else a + (r'\quad\Longrightarrow\quad ' if '=' in a else '=') + b) + '$$'


def generate_expansion(settings, *, existing=(), with_nodes=False):
    count = int(settings['count'])
    if not 1 <= count <= 10000:
        raise ValueError('題數須介於 1 與 10000')
    p = float(settings['probability'])
    if not 0 <= p <= 1: raise ValueError('標準化概率須介於 0 與 1')
    mapping = compile_table(table_rows(settings), settings)
    fallback = mapping.pop('*')[1]
    rng = make_rng(settings['random_mode'], settings['seed'])
    targets = parse_targets(settings['balanced_targets']) if settings['random_mode'] == '偽隨機' else ()
    def candidate():
        node = Parser(settings['template'], fallback, rng=rng,
                           balanced_targets=targets, symbol_domains=mapping).parse()
        def expand_latex(n):
            if n.kind == 'eq':
                return expand_latex(n.left) + '=' + expand_latex(n.right)
            value = sp.expand(to_sympy(n))
            if value.has(sp.zoo, sp.nan, sp.oo, -sp.oo):
                raise ValueError('生成了未定義的式子')
            return sp.latex(value, order='lex')
        expanded = expand_latex(node)
        original = normalize_expression(node, p, rng)
        return original, expanded, node
    output = settings.get('expansion_output', '展開式')
    records = collect_questions(count, candidate, unique=settings['random_mode'] == '偽隨機',
                             existing=existing, key=lambda pair: question_key(expansion_line(pair[:2], output)))
    return records if with_nodes else [record[:2] for record in records]


def generate_batch(settings, *, existing=(), with_answers=False):
    mode = settings.get('generator_mode', 'main mode')
    if mode == COMPLETION_MODE:
        records = generate_completion(settings, existing=existing)
        return records if with_answers else [question for question, _ in records]
    if mode == 'expansion':
        output = settings.get('expansion_output', '展開式')
        if output not in ('展開式', '原式', '原式＝展開式'):
            raise ValueError('未知的展開輸出模式')
        if with_answers:
            return [(expansion_line((original, expanded), output), answer_latex(node))
                    for original, expanded, node in generate_expansion(settings, existing=existing, with_nodes=True)]
        return [expansion_line(pair, output) for pair in generate_expansion(settings, existing=existing)]
    if mode != 'main mode':
        raise ValueError('未知的生成模式')
    mapping = compile_table(table_rows(settings), settings)
    fallback = mapping.pop('*')[1]
    result = generate_questions(int(settings['count']), fallback, settings['template'],
                                float(settings['probability']),
                                rng=make_rng(settings['random_mode'], settings['seed']),
                                balanced_targets=parse_targets(settings['balanced_targets'])
                                if settings['random_mode'] == '偽隨機' else (), symbol_domains=mapping,
                                unique=settings['random_mode'] == '偽隨機', existing=existing,
                                with_nodes=with_answers)
    if with_answers:
        return [(question, answer_latex(node)) for question, node in result]
    return [line for line in result.splitlines() if line.strip()]


def question_recipe(sources):
    """Group consecutive questions from the same original batch."""
    result = []
    previous = None
    for source in sources:
        if source is previous and result:
            result[-1]['count'] = str(int(result[-1]['count']) + 1)
        else:
            result.append(dict(source, count='1'))
        previous = source
    return result


def load_question_presets(path=None):
    path = QUESTION_PRESETS_PATH if path is None else Path(path)
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ValueError('出題 Preset 格式錯誤')
    for name, batches in data.items():
        if not isinstance(batches, list) or not batches:
            raise ValueError('出題 Preset 批次格式錯誤')
        for batch in batches:
            if not isinstance(batch, dict) or any(not isinstance(batch.get(k), str) for k in DEFAULT_SETTINGS if k not in ('generator_mode', 'expansion_output', 'domain_library', 'distribution_library', 'context', 'answer_back', 'context_min_lines')):
                raise ValueError('出題 Preset 參數格式錯誤')
            if 'context_min_lines' in batch and batch['context_min_lines'] not in ('0','1','2','3'):
                raise ValueError('出題 Preset Context 預留行數錯誤')
            if 'answer_back' in batch and batch['answer_back'] not in ('0','1'):
                raise ValueError('出題 Preset 背面答案參數格式錯誤')
            if 'context' in batch and not isinstance(batch['context'], str):
                raise ValueError('出題 Preset Context 格式錯誤')
            if int(batch['count']) <= 0:
                raise ValueError('出題 Preset 題數錯誤')
    return data


def regenerate_recipe(recipe, *, with_answers=False):
    questions, sources, answers = [], [], []
    for batch in recipe:
        snapshot = dict(DEFAULT_SETTINGS, **batch)
        generated = generate_batch(snapshot, existing=questions, with_answers=with_answers)
        if with_answers:
            questions.extend(question for question, _ in generated)
            answers.extend(answer for _, answer in generated)
        else:
            questions.extend(generated)
        sources.extend([snapshot] * len(generated))
    return (questions, sources, answers) if with_answers else (questions, sources)


def question_generator(initial_mode=None):
    root = tk.Tk()
    root.title(f'數學題目生成器  v{VERSION}')
    root.geometry('1000x880')
    frame = ttk.Frame(root, padding=12)
    frame.pack(fill='x')
    frame.columnconfigure(1, weight=1)
    remembered = load_settings()
    if initial_mode is not None:
        remembered['generator_mode'] = initial_mode
    if remembered['context_min_lines'] not in ('0','1','2','3'):
        remembered['context_min_lines'] = '0'
    if remembered['answer_back'] not in ('0', '1'):
        remembered['answer_back'] = '1'
    if remembered['generator_mode'] not in GENERATOR_MODES:
        remembered['generator_mode'] = 'main mode'
    if remembered['expansion_output'] not in ('展開式', '原式', '原式＝展開式'):
        remembered['expansion_output'] = '展開式'
    variables = {key: tk.StringVar(value=value)
                 for key, value in remembered.items()}
    count, domain, algebra, pool, template, probability, random_mode, seed, balanced_targets = (
        variables[key] for key in ('count','domain','algebra','pool','template','probability','random_mode','seed','balanced_targets')
    )
    context_bar = ttk.Frame(root, padding=(12, 8, 12, 0))
    context_bar.pack(fill='x', before=frame)
    context_bar.columnconfigure(1, weight=1)
    ttk.Label(context_bar, text='Context').grid(row=0, column=0, sticky='nw', padx=(0,8))
    context_text = tk.Text(context_bar, height=3, wrap='none', font=('TkDefaultFont', 12),
                           undo=True, relief='solid', borderwidth=1)
    context_text.grid(row=0, column=1, sticky='ew')
    context_text.insert('1.0', variables['context'].get())
    context_text.edit_modified(False)
    context_scroll = ttk.Scrollbar(context_bar, orient='horizontal', command=context_text.xview)
    context_scroll.grid(row=1, column=1, sticky='ew')
    context_text.configure(xscrollcommand=context_scroll.set)
    context_controls = ttk.Frame(context_bar)
    context_controls.grid(row=2, column=1, sticky='ew')
    ttk.Label(context_controls, text='預留行數（0=自動）').pack(side='left')
    ttk.Combobox(context_controls, textvariable=variables['context_min_lines'],
                 values=('0','1','2','3'), width=4, state='readonly').pack(side='left', padx=6)
    context_status = tk.StringVar()
    ttk.Label(context_controls, textvariable=context_status).pack(side='left', padx=8)
    def context_line_status():
        value = context_text.get('1.0','end-1c')
        n = value.count('\n')+1 if value else 0
        context_status.set(f'{n}/3 行' if n <= 3 else f'{n}/3 行：請刪除多餘行')
    def text_to_context(event=None):
        if context_text.edit_modified():
            context_text.edit_modified(False)
            value = context_text.get('1.0','end-1c')
            if variables['context'].get() != value:
                variables['context'].set(value)
            context_line_status()
    def context_to_text(*args):
        value = variables['context'].get()
        if context_text.get('1.0','end-1c') != value:
            context_text.delete('1.0','end')
            context_text.insert('1.0',value)
            context_text.edit_modified(False)
        context_line_status()
    context_text.bind('<<Modified>>', text_to_context)
    variables['context'].trace_add('write',context_to_text)
    context_line_status()
    fields = [('新增題數', count), ('式子模板（支援 =；s 隨機 + 或 -）', template),
              ('標準化概率 [0,1]', probability)]
    for i, (label, var) in enumerate(fields):
        field_label = ttk.Label(frame, text=label)
        field_label.grid(row=i, column=0, sticky='w', pady=4)
        if var is template:
            template_label = field_label
        ttk.Entry(frame, textvariable=var).grid(row=i, column=1, sticky='ew', pady=4)
    generator_bar = ttk.Frame(frame)
    generator_bar.grid(row=4, column=0, columnspan=2, sticky='ew', pady=4)
    ttk.Label(generator_bar, text='生成模式').pack(side='left', padx=(0, 8))
    ttk.Combobox(generator_bar, textvariable=variables['generator_mode'],
                 values=GENERATOR_MODES, state='readonly', width=15).pack(side='left')
    ttk.Label(generator_bar, text='展開輸出').pack(side='left', padx=(16, 8))
    expansion_box = ttk.Combobox(generator_bar, textvariable=variables['expansion_output'],
                                  values=('展開式', '原式', '原式＝展開式'), state='readonly', width=16)
    expansion_box.pack(side='left')
    def update_generator_mode(*args):
        mode = variables['generator_mode'].get()
        expansion_box.configure(state='readonly' if mode == 'expansion' else 'disabled')
        template_label.configure(text='式子模板（一元二次或三次多項式）' if mode == COMPLETION_MODE
                                 else '式子模板（支援 =；s 隨機 + 或 -）')
    variables['generator_mode'].trace_add('write', update_generator_mode)
    update_generator_mode()
    table_var = variables['symbol_table']
    table_frame = ttk.LabelFrame(frame, text='佔位符管理（* 為未指定字母的預設數字集合）')
    table_frame.grid(row=3, column=0, columnspan=2, sticky='ew', pady=5)
    table_frame.columnconfigure(0, weight=1)
    tree = ttk.Treeview(table_frame, columns=('symbol', 'kind', 'domain', 'distribution', 'mapping'), show='headings', height=4)
    for col, label, width in [('symbol','佔位符',65),('kind','類型',125),('domain','抽樣集合',245),('distribution','Distribution',130),('mapping','映射公式',155)]:
        tree.heading(col, text=label)
        tree.column(col, width=width)
    tree.grid(row=0, column=0, sticky='ew')
    scroll = ttk.Scrollbar(table_frame, orient='vertical', command=tree.yview)
    scroll.grid(row=0, column=1, sticky='ns')
    tree.configure(yscrollcommand=scroll.set)
    def snapshot_settings():
        return {k:v.get() for k,v in variables.items()}
    def manage_library(which):
        key=which+'_library'
        dialog=tk.Toplevel(root); dialog.title(which.title()+' 管理'); dialog.transient(root); dialog.grab_set()
        name=tk.StringVar(); expression=tk.StringVar(value='[-10,10] - {0}'); kind=tk.StringVar(value='uniform')
        params={k:tk.StringVar(value=v) for k,v in {'p':'1','a':'1','mu':'0','zero_weight':'1'}.items()}
        names=ttk.Combobox(dialog,textvariable=name,width=35); names.grid(row=0,column=1,padx=8,pady=5)
        ttk.Label(dialog,text='名稱').grid(row=0,column=0)
        if which=='domain':
            ttk.Label(dialog,text='Domain Expression').grid(row=1,column=0)
            ttk.Entry(dialog,textvariable=expression,width=48).grid(row=1,column=1,padx=8,pady=5)
        else:
            ttk.Label(dialog,text='Weight Function').grid(row=1,column=0)
            ttk.Combobox(dialog,textvariable=kind,values=FUNCTIONS,state='readonly').grid(row=1,column=1)
            for i,(k,v) in enumerate(params.items(),2):
                ttk.Label(dialog,text=k).grid(row=i,column=0); ttk.Entry(dialog,textvariable=v).grid(row=i,column=1)
        def data(): return json.loads(variables[key].get())
        def refresh(): names.configure(values=list(data()))
        def select(event=None):
            obj=data().get(name.get())
            if obj is None: return
            if which=='domain': expression.set(obj)
            else:
                kind.set(obj['type'])
                for k,v in params.items(): v.set(str(obj.get(k,0 if k=='mu' else 1)))
        names.bind('<<ComboboxSelected>>',select)
        def save(delete=False):
            try:
                n=name.get().strip(); obj=data()
                if not n: raise ValueError('請輸入名稱')
                if delete:
                    if n not in obj: return
                    del obj[n]
                elif which=='domain':
                    if n in DOMAINS: raise ValueError('不能覆寫內建數字域')
                    value=expression.get().strip()
                    if not parse_domain(value): raise ValueError('數字域不得為空')
                    obj[n]=value
                else:
                    if n in FUNCTIONS: raise ValueError('不能覆寫內建權重函數')
                    config={'type':kind.get()}
                    for k in (() if kind.get()=='uniform' else ('p','a','mu') if kind.get()=='power' else ('p','zero_weight')): config[k]=float(params[k].get())
                    probabilities([1,2,3],config); obj[n]=config
                snap=snapshot_settings(); snap[key]=json.dumps(obj,ensure_ascii=False)
                compile_table(current_rows(),snap)
                variables[key].set(snap[key]); refresh()
            except (ValueError,KeyError,OverflowError,ZeroDivisionError) as e: messagebox.showerror('設定錯誤',str(e),parent=dialog)
        ttk.Button(dialog,text='新增／儲存',command=save).grid(row=7,column=0,pady=8)
        ttk.Button(dialog,text='刪除',command=lambda:save(True)).grid(row=7,column=1,pady=8)
        refresh()
    def current_rows():
        return table_rows({k: v.get() for k,v in variables.items()})
    def refresh_table(*args):
        tree.delete(*tree.get_children())
        try:
            for symbol, row in current_rows().items():
                kind, spec = row[:2]
                tree.insert('', 'end', iid=symbol, values=(symbol, KIND_LABELS.get(kind, kind), '—' if kind=='mapped' else spec, (row[2] if len(row)>2 else 'uniform') if kind not in ('algebra','mapped') else '—', spec if kind=='mapped' else '—'))
        except (ValueError, TypeError):
            pass
    def edit_row(edit=False):
        selected = tree.selection()
        if edit and not selected:
            return
        old = selected[0] if edit else None
        rows = current_rows()
        dialog = tk.Toplevel(root)
        dialog.title('編輯佔位符' if edit else '新增佔位符')
        dialog.transient(root)
        dialog.grab_set()
        sym = tk.StringVar(value=old or '')
        kind = tk.StringVar(value=KIND_LABELS[rows[old][0] if old else 'number'])
        spec = tk.StringVar(value=rows[old][1] if old and rows[old][0]!='mapped' else domain.get())
        map_var = tk.StringVar(value=rows[old][1] if old and rows[old][0]=='mapped' else '')
        ttk.Label(dialog,text='佔位符').grid(row=0,column=0,padx=8,pady=5)
        ttk.Entry(dialog,textvariable=sym,state='readonly' if old == '*' else 'normal').grid(row=0,column=1,padx=8)
        ttk.Label(dialog,text='類型').grid(row=1,column=0,padx=8,pady=5)
        ttk.Combobox(dialog,textvariable=kind,values=(KIND_LABELS['number'],) if old == '*' else tuple(KIND_LABELS.values()),state='readonly').grid(row=1,column=1,padx=8)
        ttk.Label(dialog,text='Domain（區間／集合運算）').grid(row=2,column=0,padx=8,pady=5)
        chooser = ttk.Combobox(dialog,textvariable=spec,width=40)
        chooser.grid(row=2,column=1,padx=8)
        dist_var = tk.StringVar(value=rows[old][2] if old and len(rows[old])>2 else 'uniform')
        ttk.Label(dialog,text='Distribution').grid(row=4,column=0,padx=8,pady=5)
        dist_box = ttk.Combobox(dialog,textvariable=dist_var,values=list(distribution_library(snapshot_settings())),state='readonly',width=40)
        dist_box.grid(row=4,column=1,padx=8)
        single_var = tk.StringVar()
        single_label = ttk.Label(dialog, text='固定數字')
        single_entry = ttk.Entry(dialog, textvariable=single_var, width=40)
        single_label.grid(row=3, column=0, padx=8, pady=5)
        single_entry.grid(row=3, column=1, padx=8)

        ttk.Label(dialog,text='映射公式（例：2*a、a^2）').grid(row=5,column=0,padx=8,pady=5)
        map_entry = ttk.Entry(dialog,textvariable=map_var,width=40)
        map_entry.grid(row=5,column=1,padx=8)
        ttk.Label(dialog,text='來源可為數字、固定數字或固定映射；普通數字由各映射獨立抽樣一次。').grid(row=6,column=0,columnspan=2,padx=8)

        def update_single(*args):
            if kind.get() not in (KIND_LABELS['algebra'],KIND_LABELS['mapped']) and spec.get() == CUSTOM_SINGLE:
                single_label.grid()
                single_entry.grid()
            else:
                single_label.grid_remove()
                single_entry.grid_remove()

        def update_choices(*args):
            mapped = kind.get()==KIND_LABELS['mapped']
            dist_box.configure(state="disabled" if kind.get() in (KIND_LABELS['algebra'],KIND_LABELS['mapped']) else "readonly")
            chooser.configure(state='disabled' if mapped else 'normal')
            map_entry.configure(state='normal' if mapped else 'disabled')
            chooser.configure(values=list(DOMAINS) + list(domain_library(snapshot_settings())) + [CUSTOM_SINGLE] if kind.get() != KIND_LABELS['algebra'] else ['x','x,y,z','x,x^2,x^{-1},1'])
            if kind.get() == KIND_LABELS['algebra'] and spec.get() == CUSTOM_SINGLE:
                spec.set('x')
            update_single()

        # Restore the single-number editor when editing a saved singleton.
        if kind.get() not in (KIND_LABELS['algebra'],KIND_LABELS['mapped']) and spec.get() not in DOMAINS:
            try:
                single_var.set(single_number_spec(spec.get()))
                spec.set(CUSTOM_SINGLE)
            except ValueError:
                pass
        kind.trace_add('write',update_choices)
        spec.trace_add('write',update_single)
        update_choices()
        def commit():
            try:
                key = sym.get().strip()
                new = dict(rows)
                if key != old and key in new:
                    raise ValueError('佔位符已存在')
                if old is not None:
                    del new[old]
                value = single_number_spec(single_var.get()) if kind.get() not in (KIND_LABELS['algebra'],KIND_LABELS['mapped']) and spec.get() == CUSTOM_SINGLE else spec.get().strip()
                new_kind = LABEL_KINDS[kind.get()]
                new[key] = ['mapped', map_var.get().strip()] if new_kind=='mapped' else [new_kind, value] + ([dist_var.get()] if new_kind!='algebra' else [])
                compile_table(new, snapshot_settings())
                table_var.set(json.dumps(new,ensure_ascii=False))
                dialog.destroy()
            except (ValueError, KeyError, ZeroDivisionError, OverflowError) as e:
                messagebox.showerror('集合錯誤',str(e),parent=dialog)
        def preview():
            if kind.get() in (KIND_LABELS['mapped'], KIND_LABELS['algebra']):
                return
            try:
                value = single_number_spec(single_var.get()) if spec.get()==CUSTOM_SINGLE else spec.get().strip()
                vs=domain_values(value,domain_library(snapshot_settings()))
                ps=probabilities(vs,distribution_library(snapshot_settings())[dist_var.get()])
                messagebox.showinfo('分布預覽',f'元素數：{len(vs)}\n'+ '\n'.join(f'{v}: {p:.4%}' for v,p in zip(vs[:100],ps[:100])) + ('\n…' if len(vs)>100 else ''),parent=dialog)
            except (ValueError,KeyError,ZeroDivisionError,OverflowError) as e: messagebox.showerror('預覽失敗',str(e),parent=dialog)
        preview_btn=ttk.Button(dialog,text='預覽分布',command=preview)
        preview_btn.grid(row=7,column=0,pady=8)
        def preview_state(*args):
            preview_btn.configure(state='disabled' if kind.get() in (KIND_LABELS['algebra'],KIND_LABELS['mapped']) else 'normal')
        kind.trace_add('write', preview_state)
        preview_state()
        ttk.Button(dialog,text='確定',command=commit).grid(row=7,column=1,pady=8)
    def remove_row():
        selected = tree.selection()
        if not selected or selected[0] == '*':
            return
        rows = current_rows()
        del rows[selected[0]]
        try:
            compile_table(rows, snapshot_settings())
        except (ValueError, KeyError, ZeroDivisionError, OverflowError) as e:
            messagebox.showerror('無法刪除',str(e))
            return
        table_var.set(json.dumps(rows,ensure_ascii=False))
    controls = ttk.Frame(table_frame)
    controls.grid(row=1,column=0,sticky='w')
    ttk.Button(controls,text='新增佔位符',command=edit_row).pack(side='left')
    ttk.Button(controls,text='編輯佔位符',command=lambda:edit_row(True)).pack(side='left')
    ttk.Button(controls,text='刪除佔位符',command=remove_row).pack(side='left')
    ttk.Button(controls,text='Domain 管理',command=lambda:manage_library('domain')).pack(side='left')
    ttk.Button(controls,text='Distribution 管理',command=lambda:manage_library('distribution')).pack(side='left')
    tree.bind('<Double-1>',lambda event:edit_row(True))
    table_var.trace_add('write',refresh_table)
    refresh_table()
    ttk.Label(frame, text='隨機模式').grid(row=6, column=0, sticky='w', pady=4)
    mode_bar = ttk.Frame(frame)
    mode_bar.grid(row=6, column=1, sticky='w')
    ttk.Radiobutton(mode_bar, text='真隨機', variable=random_mode,
                    value='真隨機').pack(side='left', padx=(0, 12))
    ttk.Radiobutton(mode_bar, text='偽隨機', variable=random_mode,
                    value='偽隨機').pack(side='left')
    ttk.Label(frame, text='Seed（選填）').grid(row=7, column=0, sticky='w', pady=4)
    seed_entry = ttk.Entry(frame, textvariable=seed)
    seed_entry.grid(row=7, column=1, sticky='ew', pady=4)

    ttk.Label(frame, text='均衡抽樣對象（例如 a,x,s）').grid(row=8, column=0, sticky='w', pady=4)
    target_entry = ttk.Entry(frame, textvariable=balanced_targets)
    target_entry.grid(row=8, column=1, sticky='ew', pady=4)

    def update_seed_state(*args):
        target_entry.configure(state='normal' if random_mode.get() == '偽隨機' else 'disabled')

    random_mode.trace_add('write', update_seed_state)
    update_seed_state()
    questions = []
    sources = []
    answers = []
    output_frame = ttk.Frame(root)
    output = tk.Listbox(output_frame, font=('Consolas', 12), selectmode=tk.EXTENDED, exportselection=False)
    vertical = ttk.Scrollbar(output_frame, orient='vertical', command=output.yview)
    horizontal = ttk.Scrollbar(output_frame, orient='horizontal', command=output.xview)
    output.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    output.grid(row=0, column=0, sticky='nsew')
    vertical.grid(row=0, column=1, sticky='ns')
    horizontal.grid(row=1, column=0, sticky='ew')
    output_frame.rowconfigure(0, weight=1)
    output_frame.columnconfigure(0, weight=1)
    status = tk.StringVar(value='目前題數：0')

    def refresh_questions():
        output.delete(0, tk.END)
        for i, question in enumerate(questions, 1):
            output.insert(tk.END, f'{i:03d}  {question}')
        status.set(f'目前題數：{len(questions)}')

    def question_text():
        return '\n'.join(questions)

    def delete_questions():
        indices = output.curselection()
        if not indices:
            messagebox.showwarning('提示', '請先選取要刪除的題目。')
            return
        for i in reversed(indices):
            del questions[i]
            del sources[i]
            del answers[i]
        refresh_questions()

    def clear_questions():
        if questions and messagebox.askyesno('清空題目區', '確定清空全部題目？', parent=root):
            questions.clear()
            sources.clear()
            answers.clear()
            refresh_questions()
    buttons = ttk.Frame(root)
    buttons.pack(fill='x', padx=12)
    def remember():
        text_to_context()
        try:
            save_settings({key: var.get() for key, var in variables.items()})
            return True
        except OSError as e:
            messagebox.showwarning('設定儲存失敗', str(e))
            return False

    # 被動記憶：輸入變更後延遲儲存，避免每次按鍵都寫入檔案。
    pending = None

    def autosave():
        nonlocal pending
        pending = None
        remember()

    def schedule_save(*args):
        nonlocal pending
        if pending is not None:
            root.after_cancel(pending)
        pending = root.after(500, autosave)

    for var in variables.values():
        var.trace_add('write', schedule_save)

    preset_bar = ttk.Frame(root, padding=(12, 0, 12, 8))
    preset_bar.pack(fill='x', before=buttons)
    ttk.Label(preset_bar, text='Preset').pack(side='left', padx=(0, 8))
    preset_var = tk.StringVar()
    preset_box = ttk.Combobox(preset_bar, textvariable=preset_var, state='readonly', width=30)
    preset_box.pack(side='left', padx=4)
    try:
        presets = load_presets()
        preset_ok = True
    except (OSError, ValueError) as e:
        presets = {}
        preset_ok = False
        messagebox.showwarning('Preset 讀取失敗', str(e))
    preset_box.configure(values=list(presets))

    def add_preset():
        text_to_context()
        if not preset_ok:
            messagebox.showerror('Preset 錯誤', '請先修復設定檔，避免覆寫原有資料。')
            return
        name = simpledialog.askstring('新增 Preset', '請輸入設定名稱：', parent=root)
        if not name or not name.strip():
            return
        name = name.strip()
        if name in presets and not messagebox.askyesno('覆寫 Preset', f'覆寫「{name}」？'):
            return
        updated = dict(presets)
        updated[name] = {key: var.get() for key, var in variables.items()}
        try:
            save_presets(updated)
        except OSError as e:
            messagebox.showerror('Preset 儲存失敗', str(e))
            return
        presets.clear()
        presets.update(updated)
        preset_box.configure(values=list(presets))
        preset_var.set(name)

    def delete_preset():
        if not preset_ok:
            messagebox.showerror('Preset 錯誤', '請先修復設定檔，避免覆寫原有資料。')
            return
        name = preset_var.get()
        if name not in presets:
            messagebox.showwarning('提示', '請先選擇要刪除的 Preset。')
            return
        if not messagebox.askyesno('刪除 Preset', f'確定刪除「{name}」？', parent=root):
            return
        updated = dict(presets)
        del updated[name]
        try:
            save_presets(updated)
        except OSError as e:
            messagebox.showerror('Preset 儲存失敗', str(e))
            return
        presets.clear()
        presets.update(updated)
        preset_box.configure(values=list(presets))
        preset_var.set('')

    def apply_preset(event=None):
        selected = presets.get(preset_var.get())
        if selected is None:
            return
        for key, value in selected.items():
            if key == 'domain' and value not in DOMAINS:
                value = DEFAULT_SETTINGS[key]
            if key == 'random_mode' and value not in ('真隨機', '偽隨機'):
                value = DEFAULT_SETTINGS[key]
            if key == 'context_min_lines' and value not in ('0','1','2','3'):
                value = DEFAULT_SETTINGS[key]
            if key == 'answer_back' and value not in ('0','1'):
                value = DEFAULT_SETTINGS[key]
            variables[key].set(value)
        remember()

    preset_box.bind('<<ComboboxSelected>>', apply_preset)
    ttk.Button(preset_bar, text='新增 Preset', command=add_preset).pack(side='left', padx=4)
    ttk.Button(preset_bar, text='載入 Preset', command=apply_preset).pack(side='left', padx=4)
    ttk.Button(preset_bar, text='刪除 Preset', command=delete_preset).pack(side='left', padx=4)

    def initialize():
        if not messagebox.askyesno('初始化 Preset', '恢復預設參數？已新增的題目將保留。'):
            return
        preset_var.set('')
        for key, value in DEFAULT_SETTINGS.items():
            variables[key].set(value)
        remember()

    ttk.Button(preset_bar, text='初始化 Preset', command=initialize).pack(side='left', padx=4)

    recipe_bar = ttk.Frame(root, padding=(12, 0, 12, 8))
    recipe_bar.pack(fill='x', before=buttons)
    ttk.Label(recipe_bar, text='出題 Preset').pack(side='left', padx=(0, 8))
    recipe_var = tk.StringVar()
    recipe_box = ttk.Combobox(recipe_bar, textvariable=recipe_var, state='readonly', width=26)
    recipe_box.pack(side='left', padx=4)
    try:
        recipes = load_question_presets()
        recipe_ok = True
    except (OSError, ValueError) as e:
        recipes = {}
        recipe_ok = False
        messagebox.showwarning('出題 Preset 讀取失敗', str(e))
    recipe_box.configure(values=list(recipes))

    def store_recipes(updated, selected=''):
        if not recipe_ok:
            messagebox.showerror('出題 Preset 錯誤', '請先修復設定檔，避免覆寫原有資料。')
            return
        try:
            save_presets(updated, QUESTION_PRESETS_PATH)
        except OSError as e:
            messagebox.showerror('儲存失敗', str(e))
            return
        recipes.clear()
        recipes.update(updated)
        recipe_box.configure(values=list(recipes))
        recipe_var.set(selected)

    def add_recipe():
        if not questions:
            messagebox.showwarning('提示', '題目區沒有題目。')
            return
        name = simpledialog.askstring('新增出題 Preset', '請輸入名稱：', parent=root)
        if not name or not name.strip():
            return
        name = name.strip()
        if name in recipes and not messagebox.askyesno('覆寫', f'覆寫「{name}」？', parent=root):
            return
        store_recipes(dict(recipes, **{name: question_recipe(sources)}), name)

    def apply_recipe():
        recipe = recipes.get(recipe_var.get())
        if recipe is None:
            return
        if questions and not messagebox.askyesno('載入出題 Preset', '重新生成並取代目前題目區？', parent=root):
            return
        try:
            new_questions, new_sources, new_answers = regenerate_recipe(recipe, with_answers=True)
        except (ValueError, KeyError, IndexError, ZeroDivisionError, OverflowError) as e:
            messagebox.showerror('生成錯誤', str(e))
            return
        questions[:] = new_questions
        sources[:] = new_sources
        answers[:] = new_answers
        refresh_questions()

    def delete_recipe():
        name = recipe_var.get()
        if name in recipes and messagebox.askyesno('刪除出題 Preset', f'確定刪除「{name}」？', parent=root):
            updated = dict(recipes)
            del updated[name]
            store_recipes(updated)

    def show_recipe():
        recipe = recipes.get(recipe_var.get()) if recipe_var.get() else question_recipe(sources)
        if not recipe:
            return
        text = '\n'.join(f"{i}. [{batch.get('generator_mode', 'main mode')}] {batch['template']}  × {batch['count']} 題" for i, batch in enumerate(recipe, 1))
        messagebox.showinfo('出題配置', text, parent=root)

    for label, command in [('新增出題 Preset', add_recipe), ('載入並出題', apply_recipe),
                           ('刪除', delete_recipe), ('查看配置', show_recipe)]:
        ttk.Button(recipe_bar, text=label, command=command).pack(side='left', padx=4)

    def on_close():
        if remember() or messagebox.askyesno('離開', '設定未儲存，仍要離開？'):
            root.destroy()

    def generate():
        text_to_context()
        try:
            snapshot = {key: var.get() for key, var in variables.items()}
            result = generate_batch(snapshot, existing=questions, with_answers=True)
            questions.extend(question for question, _ in result)
            answers.extend(answer for _, answer in result)
            sources.extend([snapshot] * len(result))
            refresh_questions()
            output.see(tk.END)
            remember()
        except (ValueError, KeyError, IndexError, ZeroDivisionError, OverflowError) as e:
            messagebox.showerror('生成錯誤', str(e))
    def copy():
        root.clipboard_clear()
        root.clipboard_append(question_text())
    def save_pdf():
        text_to_context()
        text = question_text()
        if not text.strip():
            messagebox.showwarning('提示', '請先生成題目')
            return
        path = filedialog.asksaveasfilename(defaultextension='.pdf',
                                             filetypes=[('PDF', '*.pdf')],
                                             initialfile='questions.pdf')
        if not path:
            return
        try:
            export_pdf(text, path, context=variables['context'].get(),
                       answers=answers if variables['answer_back'].get() == '1' else None,
                       context_min_lines=variables['context_min_lines'].get())
            messagebox.showinfo('完成', f'PDF 已儲存：\n{path}')
        except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            messagebox.showerror('PDF 輸出錯誤', str(e))
    def preview():
        text_to_context()
        text = question_text()
        if not text.strip():
            messagebox.showwarning('提示', '請先生成題目')
            return
        try:
            preview_pdf(text, context=variables['context'].get(),
                        answers=answers if variables['answer_back'].get() == '1' else None,
                       context_min_lines=variables['context_min_lines'].get())
        except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            messagebox.showerror('PDF 預覽錯誤', str(e))
    ttk.Button(buttons, text='預覽結果', command=preview).pack(side='left', padx=4)
    ttk.Button(buttons, text='輸出 PDF', command=save_pdf).pack(side='left', padx=4)
    ttk.Button(buttons, text='新增題目', command=generate).pack(side='left', padx=4)
    ttk.Button(buttons, text='複製 LaTeX', command=copy).pack(side='left', padx=4)
    ttk.Button(buttons, text='刪除題目', command=delete_questions).pack(side='left', padx=4)
    ttk.Button(buttons, text='清空題目區', command=clear_questions).pack(side='left', padx=4)
    answer_button_text = tk.StringVar()
    def answer_button_status(*args):
        answer_button_text.set('輸出答案：開啟' if variables['answer_back'].get() == '1'
                               else '輸出答案：關閉')
    def toggle_answers():
        variables['answer_back'].set('0' if variables['answer_back'].get() == '1' else '1')
    variables['answer_back'].trace_add('write', answer_button_status)
    answer_button_status()
    ttk.Button(buttons, textvariable=answer_button_text, command=toggle_answers).pack(side='left', padx=4)
    root.protocol('WM_DELETE_WINDOW', on_close)
    ttk.Label(root, textvariable=status).pack(anchor='w', padx=12, pady=(8,0))
    output_frame.pack(fill='both', expand=True, padx=12, pady=10)
    output.bind('<Delete>', lambda event: delete_questions())
    def before_update():
        if questions and not messagebox.askyesno('題目尚未儲存', '更新會關閉程式，尚未輸出的題目將消失，確定繼續？', parent=root):
            return False
        return remember()
    update_status = attach_updates(root, BASE_DIR, DATA_DIR, before_update)
    ttk.Label(root, textvariable=update_status).pack(anchor='w', padx=12)
    root.mainloop()

if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--update-probe':
        sys.exit(0 if sys.argv[2] == VERSION else 1)
    lock = None
    if getattr(sys, 'frozen', False) and os.name == 'nt':
        try:
            lock = InstallLock(BASE_DIR).acquire()
        except OSError:
            error_root = tk.Tk(); error_root.withdraw()
            messagebox.showerror('無法啟動', '程式已執行、正在更新，或安裝資料夾不可寫入。', parent=error_root)
            error_root.destroy(); sys.exit(1)
    try:
        question_generator()
    finally:
        if lock: lock.close()
