import math, random, io, sys, os
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import fitz
random.seed(3)
W,H=1654,2339   # A4 200 dpi
F="/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"; FB="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
f=ImageFont.truetype(F,26); fb=ImageFont.truetype(FB,30); ft=ImageFont.truetype(FB,38)
try:
    fa=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",28)
except: fa=f
def page1(name):
    im=Image.new("RGB",(W,H),"white"); d=ImageDraw.Draw(im); y=150
    d.text((W//2-420,y),"CONTRAT DE VACATION",font=ft,fill="black"); y+=110
    lines=["Entre les soussignés :","L'Université Privée de Marrakech, représentée par son Président,",
           "ci-après dénommée « l'Université », d'une part,",f"Et M./Mme {name}, ci-après dénommé(e) « le Vacataire », d'autre part,",
           "Il a été convenu ce qui suit :","","Article 1 : Objet","Le présent contrat a pour objet de définir les conditions dans lesquelles",
           "le Vacataire assure des enseignements au sein de la Faculté de Médecine.","","Article 2 : Volume horaire",
           "Le volume horaire est fixé à 40 heures pour l'année universitaire 2025-2026.","","Article 3 : Honoraires",
           "Les honoraires sont calculés sur la base du taux horaire en vigueur,","après service fait et présentation de la note d'honoraires.",
           "","Article 4 : Obligations du Vacataire","Le Vacataire s'engage à respecter le règlement intérieur et le calendrier",
           "pédagogique arrêté par l'Université."]
    for l in lines:
        d.text((140,y),l,font=fb if l.startswith("Article") else f,fill="black"); y+=48
    return im
def scribble(d,x,y,w,h,color,width=4):
    pts=[]
    n=random.randint(3,5)
    for i in range(160):
        t=i/159
        px=x+t*w+12*math.sin(t*n*2*math.pi*1.7)
        py=y+h/2+h/2*math.sin(t*n*2*math.pi)*math.cos(t*3)
        pts.append((px,py))
    d.line(pts,fill=color,width=width,joint="curve")
    d.line([(x+w*0.1,y+h*0.9),(x+w*0.95,y+h*0.75)],fill=color,width=width)
def stamp(d,cx,cy,r,color):
    d.ellipse((cx-r,cy-r,cx+r,cy+r),outline=color,width=6); d.ellipse((cx-r+25,cy-r+25,cx+r-25,cy+r-25),outline=color,width=3)
    d.text((cx-110,cy-15),"UNIVERSITE PRIVEE",font=ImageFont.truetype(FB,22),fill=color)
def page2(variant):
    im=Image.new("RGB",(W,H),"white"); d=ImageDraw.Draw(im); y=150
    lines=["Article 5 : Durée","Le présent contrat prend effet à la date de sa signature et expire à la fin",
           "de l'année universitaire 2025-2026.","","Article 6 : Résiliation","Le contrat peut être résilié par l'une des parties moyennant un préavis",
           "de quinze jours.","","Article 7 : Litiges","Tout litige est soumis aux juridictions compétentes de Marrakech.","",
           "Fait à Marrakech, le 15/09/2025, en deux exemplaires originaux."]
    for l in lines:
        d.text((140,y),l,font=fb if l.startswith("Article") else f,fill="black"); y+=48
    y+=90
    if variant=="ar":
        d.text((170,y),"Pour l'Université",font=fb,fill="black"); d.text((170,y+45),"Le Président",font=f,fill="black")
        d.text((1050,y),"Le Vacataire / المتعاقد",font=fb,fill="black"); d.text((1050,y+45),"(Lu et approuvé)",font=f,fill="black")
    else:
        d.text((170,y),"Pour l'Université",font=fb,fill="black"); d.text((170,y+45),"Le Président",font=f,fill="black")
        d.text((1080,y),"Le Vacataire",font=fb,fill="black"); d.text((1080,y+45),"(Lu et approuvé)",font=f,fill="black")
    sy=y+130
    blue=(25,45,160); purple=(110,40,150); black=(20,20,20)
    if variant in ("both","inst","ar"):
        stamp(d,330,sy+130,150,purple); scribble(d,220,sy+60,260,110,blue)
    if variant in ("both","ar"):
        scribble(d,1060,sy+40,330,140,blue); d.text((1070,sy+190),"Lu et approuve",font=ImageFont.truetype(F,24),fill=blue)
    if variant=="vac_black":
        scribble(d,1060,sy+40,330,140,black,5)
    return im
def scanify(im,ang):
    im=im.rotate(ang,expand=False,fillcolor="white",resample=Image.BICUBIC)
    im=im.filter(ImageFilter.GaussianBlur(0.6))
    px=im.load()
    for _ in range(4000):
        x,y=random.randrange(W),random.randrange(H); px[x,y]=(180,180,180)
    return im
OUT = sys.argv[1] if len(sys.argv) > 1 else "."
for v,name in [("both","FICTIF Youssef"),("inst","EXEMPLE Salma"),("none","TESTEUR Karim"),("vac_black","MODELE Hind"),("ar","ESSAI Omar")]:
    doc=fitz.open()
    for im in (page1(name),page2(v)):
        im=scanify(im,random.uniform(-0.8,0.8)); b=io.BytesIO(); im.save(b,"JPEG",quality=80)
        pg=doc.new_page(width=595,height=842); pg.insert_image(pg.rect,stream=b.getvalue())
    fn=f"{OUT}/Contrat_{name.replace(' ','_')}_{v}.pdf"; doc.save(fn); print(fn)
