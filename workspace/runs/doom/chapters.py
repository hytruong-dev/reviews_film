from cut import *
chapters={34:"Nếu chỉ còn một Trái Đất",280:"Người Nhện xin thêm thời gian",645:"Bộ Tứ và nửa chìa khóa",1181:"Sinh nhật con trai Steve",1404:"Vì sao Loki gõ cửa",1899:"Lời hứa của Thor",2066:"Hai đội cùng một cái tên",2281:"Người bạn cũ trở về",2400:"Kế hoạch ba khẩu pháo",2826:"Trở lại thế giới dị nhân",3191:"Hai quốc vương và nguồn năng lượng",3449:"Hai ông bố đi tìm Loki",3755:"Cuộc gặp của Charles và Erik",4008:"Bản nhạc trong kho ký ức",4387:"Lời buộc tội của Doom",4609:"Những khẩu pháo đổi mục tiêu",4910:"Sue và sức ép của nước",5167:"Cuộc gọi về nhà của Scott",5498:"Lựa chọn của Magneto",5769:"Câu hỏi Reed không thể trả lời",6001:"Những người sống sót",6360:"Một lời cầu nguyện",6571:"Niềm tin dành cho Bob",6806:"Bộ sưu tập của Doom",7073:"Cái giá của cuộc hội ngộ",7525:"Lời hẹn trở về",7816:"Những tấm thiệp không người nhận",8002:"Ai viết lại lịch sử?",8136:"Chấm điểm và tranh luận",8951:"Sau phần kết"}
def stamp(t):
 t=int(t)
 return (f'{t//3600}:' if t>=3600 else '')+f'{t//60%60:02}:{t%60:02}'
notes=[]
t=0
exact=True
for j,l in enumerate(lines(),1):
 a,b,s=l.split(' ',2)
 f=Path('cuts/'+key(l)+'.json')
 if not f.exists():exact=False
 if int(a) in chapters:notes.append(stamp(t)+'  '+chapters[int(a)])
 t+=sum(c[2] for c in json.loads(f.read_text()))/30 if f.exists() else len(s.split())*60/335
Path('chuong.txt').write_text(('' if exact else 'Dự kiến\n')+'\n'.join(notes),encoding='utf8')
print(stamp(t),exact)

