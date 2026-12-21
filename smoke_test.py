import re
import question_generator_v18 as q
import expansion_generator as e
import sympy as sp

settings = dict(q.DEFAULT_SETTINGS, count='21', seed='42', random_mode='偽隨機')
items = q.generate_batch(settings)
assert len(items) == 21 and items == q.generate_batch(settings)
assert all(s.startswith('$$') and s.endswith('$$') for s in items)
assert q.latex_document('\n'.join(items)).count(r'\newpage') == 1
settings = dict(e.DEFAULT_SETTINGS, count='20', seed='42', random_mode='偽隨機')
assert len(e.generate(settings)) == 20 and e.generate(settings) == e.generate(settings)
x, y = sp.symbols('x y')
node = q.Parser('(x+y)(x-y)', [1], symbol_domains={'x':('algebra',['x']), 'y':('algebra',['y'])}).parse()
assert sp.expand(e.to_sympy(node)) == x*x-y*y
print('Smoke tests passed.')

# Fixed numeric placeholders: one draw per symbol per question.
import random, json
from fractions import Fraction
rows = {'*': ['number', '非零整數 [-5,5]'], 'c': ['fixed_number', '1/2,2/3,3'], 'd': ['fixed_number', '4,5'], 'x': ['algebra', 'x']}
mapping = q.compile_table(rows)
rng = random.Random(42)
seen = set()
for _ in range(100):
    parser = q.Parser('c+c+c+d+d', [1,2,3], rng=rng, symbol_domains=mapping, balanced_targets={'c','d'})
    node = parser.parse()
    def nums(n):
        if n is None: return []
        if n.kind == 'num': return [n.value]
        return nums(n.left) + nums(n.right)
    a,b,c,d,f = nums(node)
    assert a == b == c and d == f
    assert a in mapping['c'][1] and d in mapping['d'][1]
    seen.add(a)
assert len(seen) == 3
settings = dict(e.DEFAULT_SETTINGS, count='100', seed='42', symbol_table=json.dumps(rows), template='(x+c)(x-c)')
results = e.generate(settings)
assert all(' x' not in expanded.replace('x^{2}', '') for _,expanded in results)
assert results == e.generate(settings)
settings = dict(q.DEFAULT_SETTINGS, count='20', seed='42', symbol_table=json.dumps(rows), template='c+c')
assert q.generate_batch(settings) == q.generate_batch(settings)
assert len(q.generate_batch(settings)) == 20
try:
    q.compile_table({'*':['fixed_number','1,2']})
except ValueError:
    pass
else:
    raise AssertionError('Wildcard cannot be fixed')
print('Fixed placeholder tests passed.')
from tempfile import TemporaryDirectory
from pathlib import Path
with TemporaryDirectory() as tmp:
    path = Path(tmp) / 'presets.json'
    q.save_presets({'fixed': settings}, path)
    assert q.load_presets(path)['fixed'] == settings
    q.save_presets({'fixed': [settings]}, path)
    assert q.regenerate_recipe(q.load_question_presets(path)['fixed'])[0] == q.generate_batch(settings)
    q.save_settings(settings, path)
    assert q.load_settings(path) == settings
for original, expanded in results:
    assert 'xy' not in expanded and ' x' not in expanded
print('Fixed preset/settings round-trip passed.')

# Unified mode, mixed recipes and backwards compatibility.
main = dict(q.DEFAULT_SETTINGS, count='8', seed='42', template='c+c', symbol_table=json.dumps(rows))
expanded = dict(main, generator_mode='expansion', template='(x+c)(x-c)', expansion_output='原式＝展開式')
assert q.generate_batch(expanded) == q.generate_batch(expanded)
assert all('=' in line for line in q.generate_batch(expanded))
for mode in ('原式','展開式','原式＝展開式'):
    s = dict(expanded, expansion_output=mode)
    pairs = q.generate_expansion(s)
    expected = ['$$'+(a if mode=='原式' else b if mode=='展開式' else a+'='+b)+'$$' for a,b in pairs]
    assert q.generate_batch(s) == expected
old = {k:v for k,v in main.items() if k not in ('generator_mode','expansion_output')}
with TemporaryDirectory() as tmp:
    path = Path(tmp)/'recipes.json'
    q.save_presets({'mixed':[old, expanded]},path)
    recipe = q.load_question_presets(path)['mixed']
    questions,sources = q.regenerate_recipe(recipe)
    assert questions == q.generate_batch(main)+q.generate_batch(expanded)
    assert len(questions)==16 and len(sources)==16
    assert q.regenerate_recipe(q.question_recipe(sources))[0]==questions
    q.save_presets({'legacy':old,'expanded':expanded},path)
    assert q.load_presets(path)['legacy']['generator_mode']=='main mode'
    assert q.load_presets(path)['expanded']==expanded
    q.save_settings(expanded,path)
    assert q.load_settings(path)==expanded
assert q.latex_document('\n'.join(questions)).count(r'\newpage')==0
assert q.latex_document('\n'.join(questions+questions[:1])).count(r'\newpage')==1
print('Unified mode and mixed recipe tests passed.')

# Domain expressions, independent distributions, weighted sampling and snapshots.
from number_domain import parse_domain, probabilities, weighted_bag
from collections import Counter
assert parse_domain('[-3,3] - {0}') == (-3,-2,-1,1,2,3)
assert parse_domain('(-3,3]') == (-2,-1,0,1,2,3)
assert parse_domain('[1,4)') == (1,2,3)
assert parse_domain('(1,4)') == (2,3)
assert parse_domain('([1,20] - [5,15]) | {10}') == (1,2,3,4,10,16,17,18,19,20)
assert parse_domain('{1} | {2,3} & {3}') == (1,3)
assert parse_domain('{3,3,-2} ∪ {4}') == (-2,3,4)
assert parse_domain('{1} & {2}') == ()
for bad in ('[3,1]', '[1,2', '{1/2}', '[0,1000000]', '{1} junk'):
    try: parse_domain(bad)
    except ValueError: pass
    else: raise AssertionError(bad)
assert probabilities([2,4,6], {'type':'divisor'}) == (2/9,3/9,4/9) or all(abs(a-b)<1e-12 for a,b in zip(probabilities([2,4,6], {'type':'divisor'}),(2/9,3/9,4/9)))
for kind,expected in [('prime_factor',(2,3,3)),('distinct_prime',(2,2,3)),('power',(3,5,7)),('uniform',(1,1,1))]:
    ps=probabilities([2,4,6],dict(type=kind,p=1)); assert all(abs(a-b/sum(expected))<1e-12 for a,b in zip(ps,expected))
assert probabilities([0,2],dict(type='divisor',zero_weight=0)) == (0.,1.)
try: probabilities([Fraction(1,2)],dict(type='prime_factor'))
except ValueError: pass
else: raise AssertionError('fraction must be rejected by number theoretic weight')
weighted = dict(q.DEFAULT_SETTINGS, count='7', seed='42', random_mode='偽隨機', template='c+c+a',symbol_table=json.dumps({'*':['number','{2,4,6}','divisor'],'c':['fixed_number','small','custom_weight']}),domain_library=json.dumps({'small':'[2,6] & {2,4,6}'}),distribution_library=json.dumps({'custom_weight':{'type':'divisor','p':1}}))
mp=q.compile_table(q.table_rows(weighted),weighted)
assert mp['c'][1] == (2,4,6)
assert mp['*'][1].probabilities == mp['c'][1].probabilities
sampler=q.BalancedSampler(random.Random(42),{'a'})
assert Counter(sampler.choice('a',mp['c'][1]) for _ in range(9)) == {2:2,4:3,6:4}
sampler=q.BalancedSampler(random.Random(42))
counts=Counter(sampler.choice('a',mp['c'][1]) for _ in range(18000))
assert all(abs(counts[v]/18000-p)<.015 for v,p in zip(mp['c'][1],mp['c'][1].probabilities))
for mode in ('main mode','expansion'):
    config=dict(weighted,generator_mode=mode)
    assert q.generate_batch(config)==q.generate_batch(config)
    assert len(q.generate_batch(config))==7
with TemporaryDirectory() as tmp:
    path=Path(tmp)/'test.json'
    q.save_presets({'weighted':weighted},path)
    assert q.load_presets(path)['weighted']==weighted
    q.save_presets({'weighted':[weighted]},path)
    assert q.regenerate_recipe(q.load_question_presets(path)['weighted'])[0]==q.generate_batch(weighted)
    legacy={k:v for k,v in main.items() if k not in ('domain_library','distribution_library')}
    q.save_presets({'old':[legacy]},path)
    assert q.regenerate_recipe(q.load_question_presets(path)['old'])[0]==q.generate_batch(main)
print('Domain, weights, weighted sampling and legacy recipe tests passed.')

# Equation input: same parser and fixed draw across every side.
rows_eq = {'*':['number','{2,3}'],'c':['fixed_number','{2,3,4}'],'x':['algebra','x']}
config = dict(q.DEFAULT_SETTINGS, count='32', seed='42', probability='1', symbol_table=json.dumps(rows_eq), template='(x+c)^2=c^2+2cx+x^2')
mp = q.compile_table(rows_eq)
for _ in range(100):
    node = q.Parser(config['template'], [2,3], rng=rng, symbol_domains=mp).parse()
    assert node.kind == 'eq'
    assert sp.expand(q.to_sympy(node.left)-q.to_sympy(node.right)) == 0
assert all(line.count('=')==1 for line in q.generate_batch(config))
for output in ('原式','展開式','原式＝展開式'):
    cfg = dict(config,generator_mode='expansion',expansion_output=output)
    pairs = q.generate_expansion(cfg)
    assert all(b.split('=')[0]==b.split('=')[1] for a,b in pairs)
    assert q.generate_batch(cfg)==q.generate_batch(cfg)
    assert all(line.count('=')==(2 if output=='原式＝展開式' else 1) for line in q.generate_batch(cfg))
assert q.normalize_expression(q.Parser('1=2=3',[1]).parse(),1)=='1=2=3'
for bad in ('=1','1=','1==2','(1=2)','1+=2'):
    try: q.Parser(bad,[1]).parse()
    except ValueError: pass
    else: raise AssertionError(bad)
print('Equation input tests passed.')

# Unique displayed questions, including across batches and modes.
unique = dict(q.DEFAULT_SETTINGS, count='3', random_mode='偽隨機', seed='42',
              probability='1', template='a', symbol_table=json.dumps({'*':['number','[1,6]']}))
a = q.generate_batch(unique)
b = q.generate_batch(unique, existing=a)
assert len({q.question_key(x) for x in a+b}) == 6
assert a == q.generate_batch(unique)
assert q.regenerate_recipe([unique, unique])[0] == a+b
for cfg, existing in [(unique,a+b), (dict(unique,count='7'),[])]:
    try: q.generate_batch(cfg, existing=existing)
    except ValueError as exc: assert '不同題目' in str(exc)
    else: raise AssertionError('expected bounded failure')
for output in ('原式','展開式','原式＝展開式'):
    cfg = dict(unique,generator_mode='expansion',expansion_output=output,template='(x+a)^2')
    first = q.generate_batch(cfg)
    second = q.generate_batch(cfg,existing=first)
    assert len({q.question_key(x) for x in first+second}) == 6
cross = q.generate_batch(dict(unique,generator_mode='expansion'),existing=a)
assert len({q.question_key(x) for x in a+cross})==6
# Distinct inputs can collapse to the same expanded result.
try: q.generate_batch(dict(unique,generator_mode='expansion',template='0*a',count='2'))
except ValueError as exc: assert '不同題目' in str(exc)
else: raise AssertionError('expanded duplicate accepted')
assert len(q.generate_batch(dict(unique,random_mode='真隨機',template='1',count='20'))) == 20
print('Unique questions, cross-batch/mode, exhaustion and unchanged independent mode passed.')

# Worksheet context: text header, layout, escaping, and backwards compatibility.
with TemporaryDirectory() as tmp:
    path = Path(tmp) / 'settings.json'
    old = {k:v for k,v in q.DEFAULT_SETTINGS.items() if k!='context'}
    path.write_text(json.dumps(old), encoding='utf-8')
    assert q.load_settings(path)['context']==''
    ctx = '一、化簡下列各式。'
    q.save_settings(dict(old, context=ctx),path)
    assert q.load_settings(path)['context']==ctx
    q.save_presets({'old':old,'new':dict(old,context=ctx)},path)
    assert q.load_presets(path)['old']['context']==''
    assert q.load_presets(path)['new']['context']==ctx
    q.save_presets({'legacy':[old]},path)
    assert q.load_question_presets(path)['legacy']==[old]
    text='\n'.join(f'$$x+{n}$$' for n in range(1,33))
    blank=q.latex_document(text)
    assert blank==q.latex_document(text,context='  ')
    assert r'\worksheetcontext' not in blank
    english=q.latex_document(text,context=r'Calculate: & 100% #1 $5 {x} \input{bad}')
    assert r'\fontsize{12}{14.4}\selectfont' in english
    assert r'\textbackslash{}input\{bad\}' in english
    assert r'\& 100\% \#1 \$5 \{x\}' in english
    assert english.count(r'\usebox{\worksheetcontext}')==1
    assert english.count(r'\newpage')==1
    chinese=q.latex_document(text,context=ctx)
    assert ctx in chinese and r'\usepackage{fontspec}' in chinese
    assert q.context_needs_unicode(ctx) and not q.context_needs_unicode('Calculate')
    from unittest.mock import patch
    with patch.object(q.shutil,'which',return_value=None) as which:
        try: q.export_pdf(text,path,context=ctx)
        except RuntimeError as exc: assert 'xelatex' in str(exc)
        else: raise AssertionError('expected missing engine')
        which.assert_called_once_with('xelatex')
print('Context memory, preset compatibility, LaTeX safety, layout and engine selection passed.')

# Backside answer records use exactly the sampled AST and never re-randomize.
ans_mapping={'x':('algebra',['x']), 'y':('algebra',['y'])}
def answer(expr):
    return q.answer_latex(q.Parser(expr,[1],symbol_domains=ans_mapping).parse())
for expr, expected in [
    ('2+3*4','14'), ('1/2+1/3',r'\frac{5}{6}'), ('(x+2)(x-2)','x^{2} - 4'),
    ('2x+3=7','x=2'), ('x^2=4',r'x\in \left\{-2, 2\right\}'),
    ('x=x+1',r'\varnothing'), ('x=2=3',r'\varnothing'),
    ('1/0',r'\text{Undefined}'), ('1=1',r'\text{True}'), ('1=2',r'\text{False}'),
    ('x/x',r'1\quad (x\ne 0)'), ('(x^(1/2))^2=x',r'x\in \left[0, \infty\right)'),
    ('(-8)^(1/3)','-2'), ('x+y=2','x + y=2'),
    ('0^x=0',r'x\in \left(0, \infty\right)'),
    ('0^x=1',r'\varnothing'), ('0^0',r'\text{Undefined}'),
    ('0^(-1)',r'\text{Undefined}'), ('0^3','0'),
    ('0^(x-1)=0',r'x\in \left(1, \infty\right)'),
    ('0^x',r'0\quad (x>0)'),
    ('0^x+x=2','x=2'), ('0^x+x=-2',r'\varnothing'),
    ('2^x=4','x=2'), ('x^x=x^x',r'\text{Unable to evaluate}'),
    ('(-2)^x=(-2)^x',r'\text{Unable to evaluate}')
]:
    assert answer(expr)==expected,(expr,answer(expr))
assert r'\in' in answer('x/x=1') and '0' in answer('x/x=1')
assert q.normalize_expression(q.Parser('2{3+4}',[1]).parse(),1)=='2(3+4)'
# Fixed numeric placeholders and random-sign templates are checked against independent exact arithmetic.
cfg=dict(q.DEFAULT_SETTINGS,count='30',template='a s a',seed='384',
         symbol_table=json.dumps({'*':['number','[1,30]']}),probability='1')
records=q.generate_batch(cfg,with_answers=True)
assert [x for x,y in records]==q.generate_batch(cfg)
for question,ans in records:
    m=q.question_key(question)
    match=re.fullmatch(r'(\d+)([+-])(\d+)',m)
    assert match
    a,op,b=match.groups()
    assert int(ans)==(int(a)+int(b) if op=='+' else int(a)-int(b))
# Main / expansion, cross-batch uniqueness, mixed preset regeneration.
cfg=dict(q.DEFAULT_SETTINGS,count='10',template='(x+a)^2',seed='42',random_mode='偽隨機',
         symbol_table=json.dumps({'*':['number','[1,30]'],'x':['algebra','x']}))
first=q.generate_batch(cfg,with_answers=True)
for output in ('原式','展開式','原式＝展開式'):
    exp=dict(cfg,generator_mode='expansion',expansion_output=output)
    pairs=q.generate_batch(exp,with_answers=True)
    assert [x for x,y in pairs]==q.generate_batch(exp)
    assert [y for x,y in pairs]==[y for x,y in first]
second=q.generate_batch(cfg,existing=[x for x,y in first],with_answers=True)
assert len({q.question_key(x) for x,y in first+second})==20
questions,sources,answers=q.regenerate_recipe([cfg,cfg],with_answers=True)
assert list(zip(questions,answers))==first+second
# Number of answers must match; front-only switch preserves page count.
text='\n'.join(f'$$x+{i}$$' for i in range(1,18))
answers=[str(i) for i in range(1,18)]
assert q.latex_document(text,answers=answers).count(r'\newpage')==3
assert q.latex_document(text).count(r'\newpage')==1
try: q.latex_document(text,answers=answers[:-1])
except ValueError: pass
else: raise AssertionError('mismatched answer count accepted')
with TemporaryDirectory() as tmp:
    path=Path(tmp)/'legacy.json'
    old={k:v for k,v in q.DEFAULT_SETTINGS.items() if k not in ('context','answer_back')}
    q.save_presets({'old':[old]},path)
    assert q.load_question_presets(path)['old']==[old]
    path.write_text(json.dumps(old),encoding='utf-8')
    assert q.load_settings(path)['answer_back']=='1'
print('Answer AST, equations, fractions, paired sampling, mixed recipes and duplex LaTeX passed.')

# Answer pages must follow front-page reading order, with only the answer underlined.
text='\n'.join(f'$$x+{i}$$' for i in range(1,34))
answers=[str(i*11) for i in range(1,34)]
doc=q.latex_document(text,answers=answers,context='Calculate')
pages=doc.split(r'\newpage')
assert len(pages)==6
for page_index,page in enumerate(pages):
    if page_index%2==0:
        assert r'\underline{' not in page
    else:
        pairs=re.findall(r'\\sbox\{\\answerrow\}\{(\d+)\. \$\\displaystyle\\underline\{(\d+)\}\$\}',page)
        start=(page_index//2)*16+1
        assert [(int(n),int(a)) for n,a in pairs]==[(n-start+1,n*11) for n in range(start,min(start+16,34))]
print('Back page answer order, per-page numbering and answer-only underline passed.')

# Three-line context: exact manual breaks, blank rows, indentation, reserve and memory.
assert q.context_lines('',0)==[]
assert q.context_lines('',3)==['','','']
assert q.context_lines('A\n\nB',0)==['A','','B']
assert q.context_lines('A\n',0)==['A','']
assert q.context_lines('A',3)==['A','','']
assert q.context_lines('A\r\nB',1)==['A','B']
assert q.context_latex('  A   B') == r'\ \ A\ \ \ B'
for invalid in ('A\nB\nC\nD','\n\n\n'):
    try: q.context_lines(invalid)
    except ValueError: pass
    else: raise AssertionError('four lines accepted')
three=q.latex_document(text,context='A\n\nB',answers=answers)
assert three.count(r'\noindent\usebox{\contextrow}\par')==3
assert r'\sbox{\contextrow}{\strut }' in three
assert q.latex_document(text,context='A',context_min_lines=3).count(r'\noindent\usebox{\contextrow}\par')==3
assert q.latex_document(text,context='',context_min_lines=3).count(r'\noindent\usebox{\contextrow}\par')==3
assert q.latex_document(text,context='A',answers=None).count(r'\newpage')==2
assert q.latex_document(text,context='A',answers=answers).count(r'\newpage')==5
with TemporaryDirectory() as tmp:
    path=Path(tmp)/'context.json'
    defaults={k:v for k,v in q.DEFAULT_SETTINGS.items() if k!='context_min_lines'}
    q.save_presets({'old':[defaults]},path)
    assert q.load_question_presets(path)['old']==[defaults]
    path.write_text(json.dumps(defaults),encoding='utf-8')
    assert q.load_settings(path)['context_min_lines']=='0'
    q.save_settings(dict(defaults,context='A\n\nB',context_min_lines='3',answer_back='0'),path)
    saved=q.load_settings(path)
    assert (saved['context'],saved['context_min_lines'],saved['answer_back'])==('A\n\nB','3','0')
print('Three-line Context, explicit blank rows, reserved space and answer toggle settings passed.')

# Fixed numeric mappings: dependencies are resolved once per question, lazily.
from mapping_expr import compile_mapping
from fractions import Fraction as F
rows = {'*':['number','[1,5]'], 'd':['mapped','a+c'],
        'c':['mapped','b/2'], 'b':['mapped','2a+1'],
        'a':['fixed_number','1/2,2/3,3'], 'x':['algebra','x']}
compiled=q.compile_table(rows)
rng=random.Random(19)
seen=set()
for _ in range(100):
    parser=q.Parser('d+b+a+b+c', [1], rng=rng, symbol_domains=compiled)
    tree=parser.parse()
    v=parser.fixed_values
    assert v['b']==2*v['a']+1 and v['c']==v['b']/2 and v['d']==v['a']+v['c']
    assert nums(tree)==[v['d'],v['b'],v['a'],v['b'],v['c']]
    seen.add(v['a'])
assert len(seen)==3
p=q.Parser('b-b', [1], symbol_domains=compiled)
assert q.to_sympy(p.parse()) == 0 and 'a' in p.fixed_values
assert compile_mapping('abs(-a)+a^-2+0.125+(a+1)(a-1)').evaluate(lambda _:F(2))==F(43,8)
assert compile_mapping('0.12345678901234567890123456789').evaluate(lambda _:F(1))==F('0.12345678901234567890123456789')
for bad in ('', 'a[0]', '__import__("os")', 'a//2', 'a%2', 'abs(a,a)', 's+1', '2**',
            '1.2.3', '0..5', '2.3.4', '1 2', '1 .2', '1. 2'):
    try: compile_mapping(bad)
    except ValueError: pass
    else: raise AssertionError(f'invalid formula accepted: {bad}')
for bad in (
    {'a':['mapped','a']}, {'a':['mapped','b'],'b':['mapped','a']},
    {'a':['mapped','b']},
    {'a':['mapped','b'],'b':['algebra','x']}, {'*':['mapped','1']},
):
    try: q.compile_table(bad)
    except ValueError: pass
    else: raise AssertionError(f'invalid dependency accepted: {bad}')
for bad in ('1/(a-a)', '0^0', 'a^(1/2)', 'a^101'):
    m=q.compile_table({'a':['fixed_number','2'],'b':['mapped',bad]})
    try: q.Parser('b', [1], symbol_domains=m).parse()
    except ValueError: pass
    else: raise AssertionError(f'undefined mapping accepted: {bad}')

rows={'*':['number','[1,5]'],'a':['fixed_number','[1,10]'],
      'b':['mapped','2*a'],'c':['mapped','a^2'],'x':['algebra','x']}
config=dict(q.DEFAULT_SETTINGS,symbol_table=json.dumps(rows), count='10', seed='42',
            probability='1', random_mode='偽隨機',template='x^2+bx+c')
records=q.generate_batch(config,with_answers=True)
assert records==q.generate_batch(config,with_answers=True) and len({a for a,_ in records})==10
for question,answer in records:
    assert 'x' in question and 'x' in answer
for i in range(1,11):
    r=dict(rows,a=['fixed_number',str(i)])
    m=q.compile_table(r)
    p=q.Parser('x^2+bx+c', [1], symbol_domains=m)
    node=p.parse()
    assert sp.expand(q.to_sympy(node)-(x+i)**2)==0
    expected=q.answer_latex(node)
    for mode in ('main mode','expansion'):
        st=dict(config,symbol_table=json.dumps(r),generator_mode=mode,count='1')
        assert q.generate_batch(st,with_answers=True)[0][1]==expected
config2=dict(config,generator_mode='expansion')
assert len(set(q.generate_batch(config2)))==10
for mode in ('真隨機','偽隨機'):
    st=dict(config,random_mode=mode,count='3')
    assert len(q.generate_batch(st,with_answers=True))==3
with TemporaryDirectory() as tmp:
    path=Path(tmp)/'mapping.json'
    q.save_presets({'mapped':config},path)
    saved=q.load_presets(path)['mapped']
    assert q.table_rows(saved)==rows and q.generate_batch(saved)==q.generate_batch(config)
    q.save_presets({'mapped':[config]},path)
    assert q.load_question_presets(path)['mapped']==[config]
    q.save_settings(config,path)
    assert q.table_rows(q.load_settings(path))==rows
print('Fixed mapping arithmetic, lazy dependencies, validation, both modes, answers and persistence passed.')

# Completing the square / cubic translation: exact canonical form and
# original sampled expression must be algebraically identical.
completion_symbols = {'x': ('algebra', ['x']), 'y': ('algebra', ['y'])}
def completion_node(expr):
    return q.Parser(expr, [1], symbol_domains=completion_symbols).parse()
for expr, expected in [
    ('2x^2+8x+3', r'2\left(x+2\right)^{2}-5'),
    ('(x+1)(x+3)', r'\left(x+2\right)^{2}-1'),
    ('-x^2+3x-4', r'-\left(x-\frac{3}{2}\right)^{2}-\frac{7}{4}'),
    ('(x^2+2x)/2', r'\frac{1}{2}\left(x+1\right)^{2}-\frac{1}{2}'),
    ('x^2', r'x^{2}'),
    ('x^4-x^4+x^2', r'x^{2}'),
    ('x^3+6x^2+5x+2', r'\left(x+2\right)^{3}-7\left(x+2\right)+8'),
    ('(x+1)(x+2)(x+3)', r'\left(x+2\right)^{3}-\left(x+2\right)'),
    ('(x-1)^3+2x', r'\left(x-1\right)^{3}+2\left(x-1\right)+2'),
    ('y^3-6y^2+12y-8', r'\left(y-2\right)^{3}'),
    ('x^3-2x+1', r'x^{3}-2x+1'),
    ('x^2+2^-1', r'x^{2}+\frac{1}{2}'),
]:
    node = completion_node(expr)
    form = q.complete_polynomial(node)
    assert form.latex() == expected, (expr, form.latex(), expected)
    variable = sp.Symbol(form.variable)
    shifted = variable - form.shift
    assert sp.expand(q.to_sympy(node) -
                     (form.leading*shifted**form.degree + form.linear*shifted + form.constant)) == 0
for expr in ('x+1', '2', 'x^4', 'x^2+y', 'x^2=1', 'x^2/x*x',
             'x^2+x^-1', 'x^2/(x-x)', 'x^2+0^0', 'x^2+x^(1/2)',
             'x^2+x^x', 'x^30*x'):
    try:
        q.complete_polynomial(completion_node(expr))
    except ValueError:
        pass
    else:
        raise AssertionError('invalid completion template accepted: ' + expr)

# Independent exact coefficient checks, including fractional/negative leaders.
for degree in (2, 3):
    rng = random.Random(9 + degree)
    for _ in range(100):
        coeffs = [F(rng.randint(-5, 5), rng.randint(1, 5)) for _ in range(degree + 1)]
        if not coeffs[0]:
            coeffs[0] = F(-1, 2)
        symbols = {'x': ('algebra', ['x'])}
        for name, coefficient in zip('abcd', coeffs):
            symbols[name] = ('fixed_number', [coefficient])
        template = 'ax^2+bx+c' if degree == 2 else 'ax^3+bx^2+cx+d'
        node = q.Parser(template, [1], symbol_domains=symbols).parse()
        form = q.complete_polynomial(node)
        original = sum(sp.Rational(c.numerator, c.denominator)*x**(degree-i)
                       for i,c in enumerate(coeffs))
        shifted = x - form.shift
        reconstructed = form.leading*shifted**degree + form.linear*shifted + form.constant
        assert sp.expand(original-reconstructed) == 0
        assert sp.Poly(sp.expand(original.subs(x, x+form.shift)), x).nth(degree-1) == 0

completion_settings = dict(q.DEFAULT_SETTINGS, generator_mode=q.COMPLETION_MODE,
    count='8', seed='42', random_mode='偽隨機', probability='1',
    template='(x+a)(x+b)', symbol_table=json.dumps({
        'a':['fixed_number','[1,30]'], 'b':['mapped','2*a'], 'x':['algebra','x']}))
first = q.generate_batch(completion_settings, with_answers=True)
assert first == q.generate_batch(completion_settings, with_answers=True)
assert [question for question,_ in first] == q.generate_batch(completion_settings)
assert all('}{' not in question and ')(' in question for question,_ in first)
second = q.generate_batch(completion_settings, existing=[q for q,_ in first], with_answers=True)
assert len({q.question_key(question) for question,_ in first+second}) == 16
mixed = [dict(completion_settings,count='1',template='x^2+4x+1'),
         dict(completion_settings,count='1',template='(x+1)(x+2)(x+3)'),
         main, expanded]
questions,sources,answers = q.regenerate_recipe(mixed, with_answers=True)
assert answers[:2] == [r'\left(x+2\right)^{2}-3', r'\left(x+2\right)^{3}-\left(x+2\right)']
assert len(questions) == len(sources) == len(answers) == 18
assert q.regenerate_recipe(q.question_recipe(sources), with_answers=True)[2] == answers
assert q.latex_document('\n'.join(questions),answers=answers).count(r'\newpage') == 3
with TemporaryDirectory() as tmp:
    path=Path(tmp)/'completion.json'
    q.save_settings(completion_settings,path)
    assert q.load_settings(path)==completion_settings
    q.save_presets({'completion':completion_settings},path)
    assert q.load_presets(path)['completion']==completion_settings
    q.save_presets({'mixed':mixed},path)
    rec=q.load_question_presets(path)['mixed']
    assert q.regenerate_recipe(rec,with_answers=True)[2]==answers
print('Completion mode: canonical quadratic/cubic form, exact algebra, validation, RNG, presets and duplex layout passed.')

# Ordinary numeric sources of fixed mappings are private to each mapping.
# A scripted sampler proves the exact draw order, not merely equal values.
class SequenceRandom:
    def __init__(self, values):
        self.values = iter(values)
        self.draws = []
    def choice(self, domain):
        v = next(self.values)
        assert v in domain, (v, domain)
        self.draws.append(v)
        return v

random_source_rows = {
    'a':['number','[1,30]'], 'c':['fixed_number','3'],
    'b':['mapped','ac'], 'd':['mapped','a+a+c'], 'e':['mapped','b+d'],
    'x':['algebra','x']
}
compiled = q.compile_table(random_source_rows)
scripted = SequenceRandom([2,4,3,5,6])
parser = q.Parser('a+b+a+b+d+e+c', [1], rng=scripted, symbol_domains=compiled)
assert nums(parser.parse()) == [2,12,5,12,15,27,3]
assert scripted.draws == [2,4,3,5,6]
assert parser.mapping_samples == {('b','a'):F(4), ('d','a'):F(6)}
assert 'a' not in parser.fixed_values
assert parser.fixed_values == {'b':F(12),'c':F(3),'d':F(15),'e':F(27)}
# Dependency can be omitted from the original template and resets next question.
for sample in (7,8):
    p = q.Parser('b-b', [1], rng=SequenceRandom([sample,3]), symbol_domains=compiled)
    assert nums(p.parse()) == [3*sample,3*sample]
    assert p.mapping_samples == {('b','a'):F(sample)}
fraction_rows = dict(random_source_rows,c=['fixed_number','1/2'])
p = q.Parser('b+b', [1], rng=SequenceRandom([3,F(1,2)]), symbol_domains=q.compile_table(fraction_rows))
assert nums(p.parse()) == [F(3,2),F(3,2)]
# Explicitly configured ordinary sources preserve their weighted distribution.
weighted_rows = dict(random_source_rows,a=['number','[1,30]','power'])
p = q.Parser('b+b+a', [1], rng=random.Random(13), symbol_domains=q.compile_table(weighted_rows))
v = nums(p.parse())
assert v[0] == v[1] == 3*p.mapping_samples['b','a']
assert 'a' not in p.fixed_values

# All three generators, uniqueness, reproducibility, and preset persistence.
source_cfg = dict(q.DEFAULT_SETTINGS, count='12', seed='2026', probability='1',
                  random_mode='偽隨機', template='x^2+bx+c', symbol_table=json.dumps(random_source_rows))
for mode in q.GENERATOR_MODES:
    cfg = dict(source_cfg,generator_mode=mode)
    batch = q.generate_batch(cfg,with_answers=True)
    assert batch == q.generate_batch(cfg,with_answers=True)
    assert [question for question,_ in batch] == q.generate_batch(cfg)
    assert len({q.question_key(question) for question,_ in batch}) == 12
    assert all(answer for _,answer in batch)
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/'random-source.json'
        q.save_settings(cfg,path)
        assert q.load_settings(path) == cfg
        q.save_presets({'mapping':cfg},path)
        assert q.load_presets(path)['mapping'] == cfg
        q.save_presets({'mapping':[cfg]},path)
        assert q.regenerate_recipe(q.load_question_presets(path)['mapping'],with_answers=True)[2] == [answer for _,answer in batch]
print('Ordinary numeric mapping sources: private draws, fixed results, chains, exact fractions and three generator modes passed.')
