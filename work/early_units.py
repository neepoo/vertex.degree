import collections
import json
from pathlib import Path
import re
import sys

page = sys.argv[1]
source = json.loads(Path('work/units', page + '.json').read_text(encoding='utf-8-sig'))
target = Path('work/zh', page + '.json')
marker = re.compile(r'⟦/?\d+⟧')

def markers(text):
    return collections.Counter(marker.findall(text))

if len(sys.argv) > 2 and sys.argv[2] != '-':
    count = int(sys.argv[3]) if len(sys.argv) > 3 else 40
    start = int(sys.argv[2])
    for index, text in enumerate(source[start:start+count], start):
        print(f'{index:3}: {text}')
else:
    insert_path = Path(sys.argv[3]) if len(sys.argv) > 3 else Path('work/early-insert.txt')
    document = insert_path.read_text(encoding='utf-8-sig')
    start, _, raw = document.partition('\n')
    lines = raw.rstrip('\n').split('\n')
    destination = json.loads(target.read_text(encoding='utf-8-sig')) if target.exists() else [None] * len(source)
    if len(destination) != len(source):
        raise ValueError('Source and target arrays have different lengths')
    for offset, text in enumerate(lines):
        index = int(start) + offset
        if text == '=':
            text = source[index]
        if not text or markers(text) != markers(source[index]):
            raise ValueError(f'Unit {index} marker mismatch:\nEN: {source[index]}\nZH: {text}')
        destination[index] = text
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(destination, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(f'{page}: {sum(isinstance(x, str) for x in destination)} / {len(source)} translated')
