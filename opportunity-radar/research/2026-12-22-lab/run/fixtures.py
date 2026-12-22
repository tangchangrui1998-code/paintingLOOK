import csv,os,subprocess,math,re,json,random
from PIL import Image,ImageDraw,ImageFont
from pathlib import Path
root=Path('../../2026-12-22-ai-video')
rows=lambda name:list(csv.DictReader((root/(name+'.csv')).open(encoding='utf-8-sig')))
review={r['filename']:r['decision'] for r in rows('reviews')}
for d in ['raw','mapped','lower','media','ct','exports']:Path(d).mkdir(exist_ok=True)
data=[]
for j,r in enumerate(rows('outputs')):
 n=r['filename']; s,t,st,c=n.split('_'); i=int(s[1:]) if s!='DOOR' else 3
 v=int(t[1:]); num=2 if c=='00002.mp4' else v
 a=f'Dawn-scene1-shot{i}-take{num}.mp4'
 data.append(dict(name=n,shot=i,take=num,stage=st,decision=review.get(n,'unseen'),mapped=a))
 size=(320,180) if st=='preview' else (640,360)
 bg,sun,water,land=[('#f39b71','#fff6a3','#254466','#172d42'),('#97c2d0','#fff6c8','#146979','#103b50'),('#dbc3b0','#fff8c1','#476673','#242d43'),('#897cb1','#ffd5b0','#3c4478','#212849'),('#efc883','#fffbe5','#367982','#123e4c')][(i+num)%5]
 f=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial Bold.ttf',30)
 with subprocess.Popen(['ffmpeg','-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24','-r','12','-s','640x360','-i','-','-vf','scale=%d:%d'%size,'-c:v','libx264','-preset','ultrafast','-threads','2','-pix_fmt','yuv420p','media/'+n],stdin=subprocess.PIPE) as p:
  for frame in range(36):
   img=Image.new('RGB',(640,360),bg);d=ImageDraw.Draw(img);x=130+i*64%350+frame*1.1;y=130+num*15-frame*0.9
   d.ellipse((x-62,y-62,x+62,y+62),fill=sun)
   d.polygon([(0,255)]+[(k,170+25*math.sin(i+k*.017)+15*math.cos(k*.03+num)) for k in range(0,650,10)]+[(640,260)],land)
   d.rectangle((0,208,640,360),water)
   for u in range(24):
    cx=x+math.cos(frame*.24+u*2)*16;w=42-1.4*u+8*math.sin(u*3+frame*.12)
    d.line((cx-w,211+u*4,cx+w,211+u*4),fill=bg,width=2)
   d.polygon([(0,248),(252,289),(445,319),(640,254),(640,360),(0,360)],fill=land)
   d.text((22,310),s+'   /   '+t+'   ·   '+c[:5],fill='white',font=f)
   if st=='preview':d.text((430,30),'PREVIEW',font=f,fill=land)
   p.stdin.write(img.tobytes())
  p.stdin.close();assert p.wait()==0
 for d,file in [('raw',n),('mapped',a),('lower',n.lower())]:
  if not (Path(d)/file).exists():os.link('media/'+n,d+'/'+file)
Path('files.json').write_text(json.dumps(data))
