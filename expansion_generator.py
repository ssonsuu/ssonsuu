"""Legacy entry point; expansion now lives in the main application."""
import json
import question_generator_v18 as base
from question_generator_v18 import to_sympy, generate_expansion as generate
SETTINGS_PATH = base.BASE_DIR / 'expansion_generator_settings.json'
DEFAULT_SETTINGS = dict(base.DEFAULT_SETTINGS, template='s(ax+ay)(ax+ay)', count='20', probability='1', generator_mode='expansion', symbol_table=json.dumps({'*':['number','非零整數 [-5,5]'],'x':['algebra','x'],'y':['algebra','y']},ensure_ascii=False))
if __name__ == '__main__':
    base.question_generator(initial_mode='expansion')
