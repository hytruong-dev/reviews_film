from cut import *
patch={l.split()[0]:l for l in Path("change.txt").read_text(encoding="utf8").splitlines()}
ls=lines()
Path('before.txt').write_text('\n'.join(ls),encoding='utf8')
Path('new.txt').write_text('\n'.join(patch.get(l.split()[0],l) for l in ls)+'\n',encoding='utf8')
Path('new.txt').replace('story.txt')
