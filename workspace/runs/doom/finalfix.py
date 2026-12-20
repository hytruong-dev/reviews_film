from cut import *
l=lines()[-4]
print(l)
assert l.startswith('8137 ')
new=l.replace('8137 8155','8136 8148')
import shutil
shutil.copyfile('audio/'+key(l)+'.wav','audio/'+key(new)+'.wav')
make(new)
Path('story.txt').write_text('\n'.join(new if s==l else s for s in lines())+'\n',encoding='utf8')
