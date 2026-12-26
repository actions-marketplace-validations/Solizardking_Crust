"""Closed Rust subset for the pinned SampleLayout impl. No upstream code is evaluated."""
import re

FIELDS = dict(channels='u8', width='u32', height='u32', channel_stride='usize',
              width_stride='usize', height_stride='usize')
LIMITS = {'u8': 255, 'u32': 4294967295}
PREFIX = 'image::images::flat::{impl#0}::'
TUPLES = ('strides_cwh', 'bounds', 'extents')
OPTIONS = ('index_ignoring_bounds', 'index', 'min_length')
METHODS = (*TUPLES, 'in_bounds', *OPTIONS, 'fits')


class Tokens:
    def __init__(self, text):
        self.words = re.findall(r'\w+|->|&&|\|\||==|>=|\S', text)[::-1]

    def accept(self, token):
        if self.words and self.words[-1] == token:
            self.words.pop()
            return True
        return False

    def take(self, *choices):
        if not self.words or self.words[-1] not in choices:
            raise ValueError(f'expected {choices} near {self.words[-6:][::-1]}')
        return self.words.pop()

    def need(self, pattern):
        for token in pattern.split():
            self.take(token)

    def field(self):
        self.need('self .')
        return self.take(*FIELDS)

    def args(self, variables, *, last=False):
        self.need('(')
        args = list(FIELDS)
        for index in range(3):
            if index:
                self.need(',')
            if last:
                item = self.field() + ' - 1'
                self.need('- 1')
            else:
                item = self.take(*variables)
                if self.accept('as'):
                    self.need('usize')
            args.append(item)
        self.need(')')
        return ', '.join(args)


def product_sum(tokens, params, tag):
    """Fuse checked_mul, tuple Option destructuring and checked_add binds."""
    result = []
    locals_ = []
    absent = 'false' if tag else '0'
    for _ in range(3):
        tokens.need('let')
        name = tokens.take('idx_c', 'idx_x', 'idx_y')
        tokens.need('=')
        factor = tokens.take(*params)
        tokens.need('. checked_mul (')
        stride = tokens.field()
        tokens.need(') ;')
        locals_.append(name)
        result.append(f'if {factor} != 0 && {stride} > U64_MAX / {factor} {{ return {absent}; }};')
        result.append(f'let {name} = {factor} * {stride};')
    if len(set(locals_)) != 3 or len(locals_) != 3:
        raise ValueError('expected three distinct products')
    unpack = ' , '.join(f'Some ( {name} )' for name in locals_)
    tokens.need(f'let ( {unpack} ) = ( ' + ' , '.join(locals_) + ' ) else { return None ; } ;')
    tokens.need('Some ( 0usize )')
    total = '0'
    for i in range(len(locals_)):
        tokens.need('. and_then ( | b | b . checked_add (')
        term = tokens.take(*locals_)
        tokens.need(') )')
        result.append(f'if {term} > U64_MAX - {total} {{ return {absent}; }};')
        if i < 2 or not tag:
            result.append(f'let sum{i} = {total} + {term};')
            total = f'sum{i}'
    return result + ['true' if tag else total]


def body(tokens, params, suffix):
    if suffix.startswith('_lane'):
        tokens.need('(')
        items = []
        for i in range(3):
            if i:
                tokens.need(',')
            items.append(tokens.field())
            if tokens.accept('as'):
                tokens.need('usize')
        tokens.accept(',')
        tokens.need(')')
        return [items[int(suffix[-1])]]
    if tokens.words[-1] == 'let':
        return product_sum(tokens, params, suffix == '_some')
    if tokens.accept('if'):
        if tokens.accept('!'):
            tokens.need('self . in_bounds')
            guard = tokens.args(params)
            tokens.need('{ return None ; } self . index_ignoring_bounds')
            args = tokens.args(params)
            default = 'false' if suffix == '_some' else '0'
            return [f'if !in_bounds({guard}) {{ return {default}; }};',
                    f'index_ignoring_bounds{suffix}({args})']
        empty = []
        for i in range(3):
            if i:
                tokens.need('||')
            empty.append(tokens.field() + ' == 0')
            tokens.need('== 0')
        tokens.need('{ return Some ( 0 ) ; } self . index')
        args = tokens.args(params, last=True)
        tokens.need('. and_then ( | idx | idx . checked_add (')
        delta = tokens.take('0', '1', '2')
        tokens.need(') )')
        tag = suffix == '_some'
        return [f'if {" || ".join(empty)} {{ return {"true" if tag else "0"}; }};',
                f'if !index_some({args}) {{ return {"false" if tag else "0"}; }};',
                f'let idx = index_value({args});',
                f'if idx > U64_MAX - {delta} {{ return {"false" if tag else "0"}; }};',
                'true' if tag else f'idx + {delta}']
    if tokens.words[-1] == 'self':
        tokens.need('self . min_length ( ) . is_some_and ( | min |')
        length = tokens.take(*params)
        op = tokens.take('>=', '>', '<', '==')
        tokens.need('min )')
        args = ', '.join(FIELDS)
        return [f'min_length_some({args}) && {length} {op} min_length_value({args})']
    tests = []
    for i in range(3):
        if i:
            tokens.need('&&')
        left = tokens.take(*params)
        op = tokens.take('<', '>', '==', '>=')
        tests.append(f'{left} {op} {tokens.field()}')
    return [' && '.join(tests)]


def parts(name):
    if name in TUPLES:
        return ('_lane0', '_lane1', '_lane2')
    if name in OPTIONS:
        return ('_some', '_value')
    return ('',)


def translate(source, name):
    functions = []
    for suffix in parts(name):
        tokens = Tokens(source)
        tokens.need(f'pub fn {name} ( & self')
        params = {}
        while tokens.accept(','):
            arg = tokens.take('channel', 'x', 'y', 'len')
            tokens.need(':')
            params[arg] = tokens.take('u8', 'u32', 'usize')
        tokens.need(') ->')
        if name in TUPLES:
            types = 'u8 , u32 , u32' if name == 'bounds' else 'usize , usize , usize'
            tokens.need(f'( {types} )')
        else:
            tokens.need('Option < usize >' if name in OPTIONS else 'bool')
        tokens.need('{')
        inputs = FIELDS | params
        decl = ', '.join(f'{arg}: u64' for arg in inputs)
        checks = [f'assert({arg} <= {LIMITS[kind]});' for arg, kind in inputs.items() if kind in LIMITS]
        lines = checks + body(tokens, params, suffix)
        tokens.need('}')
        if tokens.words:
            raise ValueError('unexpected trailing tokens')
        output = 'bool' if suffix in ('', '_some') else 'u64'
        functions.append(f'fn {name}{suffix}({decl}) -> {output} {{\n    ' + '\n    '.join(lines) + '\n}')
    return '\n\n'.join(functions)


def generate(rows, flat):
    lines = flat.splitlines()
    selected = {row['id']: row for row in rows}
    blocks = ['// Generated from image-rs/image SampleLayout. See LICENSE-MIT.']
    for name in METHODS:
        row = selected[PREFIX + name]
        if row['file'] != 'src/images/flat.rs' or 'macro' in row:
            raise ValueError(row)
        start = row['line'] - 1
        end = lines.index('    }', start)
        blocks.append(f"// {row['id']} at {row['file']}:{start + 1}\n" +
                      translate('\n'.join(lines[start:end+1]), name))
    return '\n\n'.join(blocks) + '\n'
