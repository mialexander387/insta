from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops
import os
F=os.path.join(os.path.dirname(os.path.abspath(__file__)),'shrifty','')
ZH,KR,BE=(255,214,0),(228,22,38),(255,255,255)
def font(name,size,w=None):
    f=ImageFont.truetype(F+name,size)
    if w:
        try: f.set_variation_by_axes([w])
        except Exception: pass
    return f
def slovo(im,t,x,y,vys,color,name='SofiaSansExtraCondensed.ttf',w=900,shir=None,ten=0.35):
    """Рисует слово так, чтобы высота букв = vys px; shir — подогнать ширину (иначе естественная). x,y — левый верх."""
    f=font(name,400,w); l,tp,r,b=f.getbbox(t)
    m=Image.new('L',(r-l+8,b-tp+8),0); ImageDraw.Draw(m).text((4-l,4-tp),t,font=f,fill=255)
    m=m.crop(m.getbbox()); k=vys/m.height
    m=m.resize((int(shir or m.width*k),int(vys)),Image.LANCZOS)
    if ten:
        sh=Image.new('L',im.size,0); sh.paste(m,(x,y+4)); sh=sh.filter(ImageFilter.GaussianBlur(10)).point(lambda v:int(v*ten))
        im.paste((0,0,0),(0,0),sh)
    im.paste(color,(x,y),m); return m.width
def kadr(src,size=(1080,1920)):
    im=Image.open(src).convert('RGB')
    return im if im.size==size else im.resize(size,Image.LANCZOS)


# Пример (обложка ролика 5, 26.12.2026). Запускать в облаке, не на ПК: рисование текста идёт на процессоре.
if __name__ == '__main__':
    d = os.path.dirname(os.path.abspath(__file__)) + os.sep
    SER, W = ('PlayfairDisplay.ttf', 500), (245, 240, 232)
    im = kadr(d + '05-kadr-chistyi.jpg')
    slovo(im, 'ОБИДУ НОСИШЬ', 70, 1300, 95, BE, shir=560)
    slovo(im, 'ТОЛЬКО', 70, 1415, 215, ZH, shir=640)
    slovo(im, 'ТЫ', 728, 1415, 215, KR, shir=275)
    slovo(im, 'им уже всё равно.', 74, 1652, 44, W, *SER)
    im.save(d + '05-oblozhka-plakat.jpg', quality=93)
