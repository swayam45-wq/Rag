"""Build the small repeated details of the FinLens waterfront at release time."""
import random


def illustrate(template):
    r = random.Random(1929)
    n = r.randint

    def layer(name, content):
        nonlocal template
        template = template.replace(f'<!-- {name} -->', ''.join(content))

    def box(x, y, w, h, fill):
        return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"/>'

    def path(d, fill):
        return f'<path d="{d}" fill="{fill}"/>'

    def tower(x, y, w, foot, tone):
        # Warm west face, shaded return and thin reflective mullions.
        left, right, pattern = palettes[tone]
        a = int(w*.7)
        h = foot-y
        cap = n(4, 13)
        return ''.join([
            box(x+3, y-cap, w-8, cap, right),
            box(x+4, y-cap, a-6, cap, left),
            box(x+w//3, y-n(12,32), 1, 32, right),
            box(x, y, w, h, right), box(x,y,a,h,left),
            box(x+2,y+4,a-3,h-4,f'url(#{pattern})'),
            box(x+a+2,y+4,w-a-3,h-4,'url(#grid)'),
            box(x,y,1,h,'#ffefbd'),
            box(x,y,w,2,'#21584c'),
            box(x+1,y+2,a-1,1,'#ffebb7'),
            *(box(x,dy,w,2,right) for dy in range(y+22,foot,45)),
        ])

    palettes = [
        ('#9ed2ba','#408b79','glass'), ('#f4d595','#508976','grid'),
        ('#3c907e','#095749','bands'), ('#b4c8a1','#306755','ribs'),
        ('#146555','#063f3a','glass'), ('#508a72','#12473e','grid'),
        ('#ddc387','#206155','bands'), ('#258774','#095044','ribs')
    ]
    distant, middle, downtown, shore, streaks, glints, suspension = ([] for _ in range(7))
    for x in range(-10, 1600, 13):
        limit = min(245, 35 + max(0,x-515)*.4)
        y = 687 - n(7,int(limit))
        w = n(9,33)
        distant.append(box(x,y,w,698-y,'#b1d6c2'))
        distant.append(box(x+4,y-n(3,20),w-7,40,'#b1d6c2'))
    for x in range(-10,1600,26):
        limit = min(250, 32 + max(0,x-535)*.34)
        y = 686 - n(7,int(limit))
        middle.append(tower(x,y,n(24,42),697,0))
    layer('distant',distant)
    layer('middle',['<g opacity=".48">',*middle,'</g>'])

    # Skyline silhouette, from distant office towers to low waterfront warehouses.
    for x,y,w,k in [(848,532,44,0),(910,472,57,0),(992,386,66,0),(1048,444,43,2),
                    (1089,369,47,3),(1240,409,62,0),(1314,326,72,4),(1415,416,58,2),
                    (1510,312,61,0),(1568,362,52,4),(768,586,40,0),(825,562,42,1),
                    (900,524,52,3),(962,503,53,2),(1030,546,57,2),(1120,509,65,4),
                    (1201,486,42,3),(1264,421,73,3),(1356,475,62,0),(1474,475,65,5)]:
        downtown.append(tower(x,y,w,682,k))
    for start, step, low, high in [(645,37,525,635),(560,30,614,664)]:
        for x in range(start,1600,step):
            y = n(max(low, 662-(x-start)//2), max(high, 664-(x-start)//2))
            downtown.append(tower(x,y,n(step,step+17),690-max(0,x-695)//40,n(1,7)))
    layer('downtown',downtown)

    def trees(x,y,size):
        leaves = []
        for color in ['#90b780','#438d68','#10604e','#083c35']:
            row = ''
            for _ in range(17):
                dx,dy,rad = x+n(-size,size),y+n(-size//3,size//3),n(2,max(3,size//2))
                row += f'M{dx} {dy}a{rad} {rad} 0 1 1 1 0Z'
            leaves.append(path(row,color))
            y += size//3
        return ''.join(leaves)

    layer('waterfront',[trees(x,691-max(0,x-695)//40,n(7,15)) for x in range(588,1600,41)])
    for x in range(0,1600,12):
        y = 698 - max(0,x-840)//50
        h = n(4,16) if x<680 else n(15,105)
        streaks.append(box(x,y,n(4,18),h,r.choice(['#37877c','#215c51','#85bfa1','#ffffe5'])))
    layer('reflections',['<g opacity=".23">',*streaks,'</g>'])
    for i,col in enumerate(['#fffdea','#3d907c','#eefbe5','#ffe7ac']):
        d = ''
        for _ in range([340,200,260,120][i]):
            x,y=n(0,1600),n(706,819)
            if i==3: x=n(670,1150)
            d+=f'M{x} {y}h{n(4,90)}l-{n(2,17)} {n(1,3)}H{x+2}Z'
        glints.append(path(d,col))
    layer('ripples',['<g class="glints" opacity=".69">',*glints,'</g>'])
    for x in range(963,1600,10):
        if x<1425:
            t = (336-(336**2-155*(x-908))**.5)/155
            y = 691-148*t-169*t*t
        else:
            t = ((90**2+15*(x-1425))**.5-90)/15
            y = 374+106*t-66*t*t
        foot = 685-(x-930)*.265
        if y<foot: suspension.append(f'M{x} {int(y)}V{int(foot)}')
    layer('suspension',['<path stroke="#114c40" stroke-width="1.15" d="',*suspension,'"/>'])
    shore.append(path('M0 694Q185 723 291 820H0ZM1240 820L1600 740V820Z','#073c31'))
    for x in range(0,310,22):
        shore.append(trees(x,646+int(x*.58),n(22,40)))
    for x in range(1290,1640,25):
        shore.append(trees(x,823-int((x-1290)*.26),n(15,32)))
    layer('shore',shore)
    return template
