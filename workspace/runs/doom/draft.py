from cut import *
from reviews_phim.schemas import ReviewScript
script=dict(movie_title="Avengers: Ngày Tận Thế",video_title_options=["Avengers: Ngày Tận Thế | Khi Người Nhện phải ngăn dị nhân cứu thế giới","Nếu phải chọn một Trái Đất, bạn cứu ai? | Review Avengers: Doomsday"],thumbnail_ideas=["Người Nhện đối diện Logan, chữ CỨU BÊN NÀO?","Steve và Doom, chữ CÁI GIÁ CỦA BÌNH YÊN"],segments=[],prompt_version="v10")
for j,l in enumerate(lines(),1):
 a,b,s=l.split(" ",2)
 a,b=int(a),int(b)
 assert b-a<=25
 dur=len(s.split())*60/335
 sec='hook' if j==1 else 'intro' if j<=3 else 'act1' if a<1900 else 'act2' if a<5800 else 'act3' if a<8118 else 'ending' if j<len(lines()) else 'outro'
 script['segments'].append(dict(segment_id=f'{j:03}',section=sec,narration_text=s,estimated_duration_sec=dur,target_scene_ids=[f'scene_{i+1:03}' for i in range(a//25,(b-1)//25+1)],visual_cues=[dict(start_offset_sec=0,end_offset_sec=dur,source_start_sec=a,source_end_sec=b,note=s)]))
Path('review_script.json').write_text(ReviewScript(**script).model_dump_json(indent=2),encoding='utf8')
