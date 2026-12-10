"""Finite integer domain expressions and independent weight functions."""
import re
import math
from fractions import Fraction
from functools import lru_cache

MAX_DOMAIN = 100000
FUNCTIONS = ('uniform', 'power', 'divisor', 'prime_factor', 'distinct_prime')
DEFAULT_DISTRIBUTIONS = {k: dict(type=k, **({'a':1,'mu':0,'p':-1} if k=='power' else {'p':1,'zero_weight':1} if k!='uniform' else {})) for k in FUNCTIONS}

class DomainParser:
    def __init__(self, text):
        text = text.translate(str.maketrans({'∪':'|','∩':'&','∖':'-','\\':'-','−':'-','，':','}))
        self.tokens = re.findall(r'\d+|[+\-\[\](){},|&]', text)
        if ''.join(self.tokens) != re.sub(r'\s+', '', text):
            raise ValueError('數字域包含不支援的符號')
        self.i = 0
    def peek(self):
        return self.tokens[self.i] if self.i < len(self.tokens) else None
    def take(self, expected=None):
        t = self.peek()
        if t is None or (expected is not None and t != expected):
            raise ValueError(f'數字域語法錯誤：預期 {expected or "元素"}')
        self.i += 1
        return t
    def integer(self):
        sign = -1 if self.peek() == '-' else 1
        if self.peek() in ('-', '+'): self.take()
        t = self.take()
        if not t.isdigit(): raise ValueError('數字域端點及集合元素必須為整數')
        value=sign*int(t)
        if abs(value)>10**12: raise ValueError("整數端點絕對值上限為 10^12")
        return value
    def parse(self):
        try: result = self.union()
        except RecursionError: raise ValueError('數字域括號巢狀過深') from None
        if self.peek() is not None: raise ValueError('數字域有多餘符號')
        return tuple(sorted(result))
    def union(self):
        a = self.intersection()
        while self.peek() in ('|','-'):
            op = self.take(); b = self.intersection()
            a = a | b if op=='|' else a-b
            if len(a)>MAX_DOMAIN: raise ValueError('數字域過大')
        return a
    def intersection(self):
        a = self.atom()
        while self.peek() == '&':
            self.take(); a &= self.atom()
        return a
    def atom(self):
        t = self.take()
        if t == '{':
            a = set()
            if self.peek() != '}':
                a.add(self.integer())
                while self.peek()==',':
                    self.take(); a.add(self.integer())
                    if len(a)>MAX_DOMAIN: raise ValueError('數字域過大')
            self.take('}'); return a
        # An opening parenthesis followed by a signed integer and comma is an interval.
        is_interval = t=='[' or (t=='(' and re.match(r'^[+-]?\d+,', ''.join(self.tokens[self.i:])))
        if is_interval:
            lo=self.integer(); self.take(','); hi=self.integer(); end=self.take()
            if end not in (')',']') or lo>hi: raise ValueError('區間端點錯誤')
            start=lo+(t=='('); stop=hi+(end==']')
            if stop-start>MAX_DOMAIN: raise ValueError('數字域過大')
            return set(range(start,stop))
        if t=='(':
            a=self.union(); self.take(')'); return a
        raise ValueError('預期區間、整數集合或括號')

@lru_cache(maxsize=128)
def parse_domain(text):
    return DomainParser(text).parse()

@lru_cache(maxsize=4096)
def factors(n):
    n=abs(n); es=[]; d=2
    while d*d<=n:
        e=0
        while n%d==0: n//=d; e+=1
        if e: es.append(e)
        d=3 if d==2 else d+2
    if n>1: es.append(1)
    return tuple(es)

def probabilities(values, config):
    kind=config.get('type','uniform')
    if kind not in FUNCTIONS: raise ValueError('未知權重函數')
    p=float(config.get('p',1)); a=float(config.get('a',1)); mu=float(config.get('mu',0)); zero=float(config.get('zero_weight',1))
    if not all(map(math.isfinite,(p,a,mu,zero))) or a<=0 or zero<0: raise ValueError('權重參數無效（a > 0，zero_weight >= 0）')
    if not values: raise ValueError('集合不得為空')
    logs=[]
    for x in values:
        if kind=='uniform': log=0.
        elif kind=='power': log=p*math.log(a+abs(float(x)-mu))
        else:
            x=Fraction(x)
            if x.denominator!=1: raise ValueError('數論權重只適用整數')
            if not x: log=math.log(zero) if zero else -math.inf
            else:
                if abs(x)>10**9: raise ValueError("數論權重的整數絕對值上限為 10^9")
                es=factors(abs(int(x)))
                base=math.prod(e+1 for e in es) if kind=='divisor' else 1+sum(es) if kind=='prime_factor' else 1+len(es)
                log=p*math.log(base)
        if math.isnan(log) or log==math.inf: raise ValueError('權重超出數值範圍')
        logs.append(log)
    peak=max(logs)
    if peak==-math.inf: raise ValueError('總權重必須大於零')
    ws=[math.exp(v-peak) for v in logs]; total=sum(ws)
    return tuple(w/total for w in ws)

class WeightedDomain(tuple):
    def __new__(cls, values, config):
        self=super().__new__(cls,values)
        self.probabilities=probabilities(self,config)
        return self

def weighted_bag(values, probabilities, size=1000):
    """Exact small rational ratios when possible; otherwise largest remainder."""
    fs=[Fraction(p).limit_denominator(1000) for p in probabilities]
    denominator=1
    for f in fs:
        denominator=math.lcm(denominator,f.denominator)
        if denominator>10000: break
    if denominator<=10000 and sum(fs)==1 and all(abs(float(f)-p)<1e-12 and (p==0 or f>0) for f,p in zip(fs,probabilities)):
        counts=[int(f*denominator) for f in fs]
    else:
        size=max(size,len(values)); raw=[p*size for p in probabilities]; counts=[math.floor(v) for v in raw]
        for i in sorted(range(len(values)),key=lambda i:raw[i]-counts[i],reverse=True)[:size-sum(counts)]: counts[i]+=1
    return [v for v,n in zip(values,counts) for _ in range(n)]
