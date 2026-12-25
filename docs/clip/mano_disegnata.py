"""Una mano disegnata (palmo, cinque dita, ombre) con i 21 punti noti: serve a provare il riconoscimento delle mani e a
girare le clip di Holo Desk e Touch OS senza riprendere nessuno. Il riconoscimento che la guarda è quello vero."""
import math

import cv2
import numpy as np

# palmo verso la camera, mano destra, dita in su; unità = lunghezza polso->base del medio (=1). y in su
BASE={0:(0,0),1:(-.36,.22),2:(-.62,.50),3:(-.80,.76),4:(-.95,.98),5:(-.30,.95),6:(-.36,1.38),7:(-.39,1.64),8:(-.41,1.87),
9:(0,1.0),10:(.0,1.48),11:(.0,1.77),12:(.0,2.02),13:(.26,.94),14:(.31,1.36),15:(.34,1.63),16:(.36,1.86),17:(.48,.82),18:(.58,1.13),19:(.64,1.34),20:(.69,1.53)}
# dita chiuse nel palmo (pugno) e solo indice e medio alzati (V)
PIEGATE={5:{6:(-.33,1.22),7:(-.30,1.02),8:(-.27,.82)},9:{10:(-.02,1.28),11:(.0,1.05),12:(.02,.82)},
         13:{14:(.27,1.18),15:(.26,.98),16:(.25,.78)},17:{18:(.52,1.02),19:(.49,.86),20:(.45,.70)}}
POLLICE_DENTRO={2:(-.52,.50),3:(-.42,.78),4:(-.12,.86)}


def mano(pizzico=0.0, pugno=0.0, vittoria=0.0):
    p={k:np.array(v,float) for k,v in BASE.items()}
    for quanto,dita in ((pugno,(5,9,13,17)),(vittoria,(13,17))):
        if quanto>0:
            for d in dita:
                for k,v in PIEGATE[d].items(): p[k]=p[k]*(1-quanto)+np.array(v)*quanto
            for k,v in POLLICE_DENTRO.items(): p[k]=p[k]*(1-quanto)+np.array(v)*quanto
    if pizzico>0:
        m=np.array([-.62,1.22]) # punto dove si toccano pollice e indice
        a={6:(-.50,1.30),7:(-.62,1.36),8:tuple(m+[.02,.05]),3:(-.78,.86),4:tuple(m-[.02,.05])}
        for k,v in a.items(): p[k]=p[k]*(1-pizzico)+np.array(v)*pizzico
    return p
def disegna(img,cx,cy,scala,rot=0.0,pizzico=0.0,ss=3,pugno=0.0,vittoria=0.0,sinistra=False):
    """scala = px polso-base medio. Restituisce i 21 punti in px."""
    p=mano(pizzico,pugno,vittoria)
    if sinistra: p={k:v*np.array([-1,1]) for k,v in p.items()}
    c,s=math.cos(rot),math.sin(rot); o=np.array([0,.9])
    P={k:np.array([cx+scala*((v-o)[0]*c-(v-o)[1]*s), cy-scala*((v-o)[0]*s+(v-o)[1]*c)]) for k,v in p.items()}
    H,W=img.shape[:2]; r=int(scala*2.2); x0,y0=int(cx-r),int(cy-r); n=2*r*ss
    lay=np.zeros((n,n,3),np.float32); mask=np.zeros((n,n),np.uint8); T=lambda q:(int((q[0]-x0)*ss),int((q[1]-y0)*ss))
    skin=(142,172,224); sh=scala*ss
    def seg(a,b,w1,w2,k=1.0):
        for t in np.linspace(0,1,26):
            q=P[a]*(1-t)+P[b]*t if isinstance(a,int) else a*(1-t)+b*t
            w=(w1*(1-t)+w2*t)*sh; cv2.circle(mask,T(q),int(w),255,-1)
            for f,g in ((1,.72),(.8,.86),(.55,.97),(.3,1.04)): cv2.circle(lay,T(q+np.array([-.02,-.02])*scala*(1-f)),int(w*f),tuple(v*g*k for v in skin),-1)
    # avambraccio e palmo
    w0=P[0]+(P[0]-P[9])*1.1
    seg(w0,P[0],.33,.30,.95)
    poly=np.array([T(P[i]) for i in (0,1,2,5,9,13,17)]+[T(P[0]+(P[17]-P[5])*.32)],np.int32)
    cv2.fillPoly(mask,[cv2.convexHull(poly)],255); cv2.fillPoly(lay,[cv2.convexHull(poly)],tuple(v*.98 for v in skin))
    for a,b in ((0,5),(0,9),(0,13),(0,17),(1,17)): seg(a,b,.24,.17,1.0)
    seg(0,1,.24,.21); seg(1,2,.21,.16,1.02)
    for ch,w in (((17,18,19,20),.115),((13,14,15,16),.13),((9,10,11,12),.135),((5,6,7,8),.13)):
        for a,b in zip(ch,ch[1:]): seg(a,b,w,w*.93)
        for j in ch[1:3]: cv2.ellipse(lay,T(P[j]),(int(w*sh*.8),max(1,int(.012*sh))),math.degrees(-rot),0,360,tuple(v*.70 for v in skin),max(1,int(.012*sh)))
    seg(2,3,.155,.14,1.03); seg(3,4,.14,.12,1.03)
    lay=cv2.GaussianBlur(lay,(0,0),.02*sh); m=cv2.GaussianBlur(mask,(0,0),.008*sh).astype(np.float32)/255
    lay=cv2.resize(lay,(2*r,2*r),interpolation=cv2.INTER_AREA); m=cv2.resize(m,(2*r,2*r),interpolation=cv2.INTER_AREA)[...,None]
    X0,Y0,X1,Y1=max(0,x0),max(0,y0),min(W,x0+2*r),min(H,y0+2*r)
    if X1>X0 and Y1>Y0:
        a=m[Y0-y0:Y1-y0,X0-x0:X1-x0]; img[Y0:Y1,X0:X1]=(img[Y0:Y1,X0:X1]*(1-a)+lay[Y0-y0:Y1-y0,X0-x0:X1-x0]*a).astype(np.uint8)
    return np.array([P[i] for i in range(21)])


def stanza(w=1280, h=720):
    """Uno sfondo neutro e sfocato, come una stanza vista da una webcam."""
    y = np.linspace(0, 1, h)[:, None, None]
    img = np.repeat((1 - y) * np.array([96, 88, 80]) + y * np.array([58, 52, 50]), w, axis=1).astype(np.uint8)
    cv2.rectangle(img, (int(w * .06), int(h * .10)), (int(w * .30), int(h * .62)), (150, 146, 138), -1)      # finestra
    cv2.rectangle(img, (int(w * .74), int(h * .16)), (int(w * .97), int(h * .86)), (70, 78, 98), -1)         # libreria
    for k in range(4):
        cv2.rectangle(img, (int(w * .755), int(h * (.20 + .16 * k))), (int(w * .955), int(h * (.31 + .16 * k))),
                      ((84, 100, 128), (110, 96, 84), (90, 112, 104), (74, 84, 122))[k], -1)
    return cv2.GaussianBlur(img, (0, 0), 26)
