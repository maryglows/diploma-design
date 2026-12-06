"""Rebuild in an empty Blender process: blender -b -P model.py -- render.
All modelling helpers accept millimetres. Generated geometry is stored in metres.
"""
import json
import math
import sys
from pathlib import Path

import bpy
import bmesh
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
P = json.loads((ROOT / "parameters.json").read_text())
D, A = P["manufacturer"], P["study"]
L, W, H = (D[k] for k in ("length", "width", "height"))
RAD, WALL = A["end_radius"], A["shell_section"]
if not bpy.app.background:
    raise RuntimeError("Run in a separate background Blender process.")
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.name = "Bench · DGY100 · компоновка 01"
sc.unit_settings.system = "METRIC"
sc.unit_settings.length_unit = "MILLIMETERS"
sc.frame_end = 40
bpy.context.preferences.filepaths.save_version = 0


def collection(name):
    c = bpy.data.collections.new(name)
    sc.collection.children.link(c)
    return c


body = collection("01 · Корпус и покрытие")
storage = collection("02 · Разделители и гнёзда")
weights = collection("03 · Десять съёмных гантелей")
access = collection("04 · Эспандеры, коврик и утяжелители")
mounts = collection("05 · Крепления лент — рабочая геометрия")
chassis = collection("06 · Колёса и опоры")
demo = collection("07 · Пример подключения · кадр 40")
studio = collection("08 · Камеры и свет")


def v(p):
    return Vector(p) * .001


def mat(name, rgb, rough, metal=0, grain=0):
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*rgb, 1)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if metal<.3: b.inputs["Specular IOR Level"].default_value=.29
    if grain:
        nodes, links = m.node_tree.nodes, m.node_tree.links
        coord = nodes.new("ShaderNodeTexCoord")
        n = nodes.new("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = grain
        n.inputs["Detail"].default_value = 2
        links.new(coord.outputs["Object"], n.inputs["Vector"])
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = .18
        bump.inputs["Distance"].default_value = .00022
        links.new(n.outputs["Fac"], bump.inputs["Height"])
        links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m


graphite = mat("Корпус · графитовый сатин", (.029,.033,.039), .36, .19, 850)
skin = mat("Опора · мелкая фактура", (.016,.019,.023), .53, .02, 1750)
inner = mat("Вкладыши · тёмный полимер", (.031,.035,.041), .49)
rubber = mat("Инвентарь · резина", (.041,.046,.054), .47, 0, 1100)
recess = mat("Углубления · антрацит", (.015,.018,.021), .56)
rim = mat("Кромка · анодированный графит", (.102,.117,.127), .33, .65)
steel = mat("Рукояти · сталь", (.48,.53,.58), .26, .9)
bright = mat("Оснастка · матовая сталь", (.36,.41,.46), .32, .82)
ink = mat("Маркировка · светло-серая", (.62,.64,.65), .52)
yellow = mat("Эспандер · жёлтый", (.95,.57,.012), .45, 0, 1150)
grey = mat("Эспандер · серый", (.27,.30,.32), .5, 0, 1150)
black = mat("Эспандер · угольный", (.021,.025,.032), .48, 0, 1150)
floor_mat = mat("Фон · тёпло-серый", (.44,.43,.40), .79)


def obj(name, data, coll, material=None):
    o = bpy.data.objects.new(name, data)
    coll.objects.link(o)
    if material:
        data.materials.append(material)
    return o


def bevel(o, mm=1.5, segments=3):
    if mm:
        b = o.modifiers.new("Радиус кромки", "BEVEL")
        b.width = mm*.001
        b.segments = segments
        b.harden_normals = True
    n = o.modifiers.new("Нормали поверхности", "WEIGHTED_NORMAL")
    n.keep_sharp = True
    return o


def mesh(name, verts, faces, coll, material=None, edge=0):
    m = bpy.data.meshes.new(name)
    m.from_pydata([v(p) for p in verts], [], faces)
    bm = bmesh.new()
    bm.from_mesh(m)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(m)
    bm.free()
    m.update()
    o = obj(name, m, coll, material)
    if edge:
        bevel(o, edge)
    return o


def rect(w, h, r, steps=14):
    points = []
    for x,z,a in [(w/2-r,h/2-r,0),(-w/2+r,h/2-r,90),
                  (-w/2+r,-h/2+r,180),(w/2-r,-h/2+r,270)]:
        for i in range(steps+1):
            t = math.radians(a+90*i/steps)
            points.append((x+r*math.cos(t),z+r*math.sin(t)))
    return points


def solid(name, outline, y1, y2, coll, material, edge=0, inside=None):
    loops = [outline] if inside is None else [outline, inside]
    n = len(outline)
    vs = [(x,y,z) for ring in loops for y in (y1,y2) for x,z in ring]
    fs = []
    for j in range(len(loops)):
        offset = 2*n*j
        for i in range(n):
            k = (i+1)%n
            fs.append([offset+i,offset+k,offset+n+k,offset+n+i])
    if inside is None:
        fs += [list(range(n)), list(range(n,2*n))]
    else:
        for i in range(n):
            j = (i+1)%n
            fs += [[i,j,2*n+j,2*n+i],[n+i,n+j,3*n+j,3*n+i]]
    return mesh(name,vs,fs,coll,material,edge)


def prof(path, x=0, z=0, theta=0):
    c,s = math.cos(theta),math.sin(theta)
    return [(x+u*c-w*s,z+u*s+w*c) for u,w in path]


def box(name, pos, size, coll, material, edge=1.5):
    x,y,z = pos
    a,b,c = (n/2 for n in size)
    o = solid(name,[(x-a,z-c),(x+a,z-c),(x+a,z+c),(x-a,z+c)],y-b,y+b,coll,material,edge)
    return o


def tube(name, points, radius, coll, material, cyclic=False):
    data = bpy.data.curves.new(name,"CURVE")
    data.dimensions = "3D"
    data.resolution_u = 1
    data.bevel_depth = radius*.001
    data.bevel_resolution = 4
    data.use_fill_caps = True
    sp = data.splines.new("POLY")
    sp.points.add(len(points)-1)
    for pt,xyz in zip(sp.points,points):
        pt.co = (*v(xyz),1)
    sp.use_cyclic_u = cyclic
    return obj(name,data,coll,material)


def cylinder(name, start, end, radius, coll, material, sides=48, edge=0):
    p,q = Vector(start),Vector(end)
    d = (q-p).normalized()
    u = d.orthogonal().normalized()
    w = d.cross(u)
    rings = [[a+radius*(u*math.cos(i*math.tau/sides)+w*math.sin(i*math.tau/sides))
              for i in range(sides)] for a in (p,q)]
    faces = [[i,(i+1)%sides,sides+(i+1)%sides,sides+i] for i in range(sides)]
    faces += [list(range(sides)),list(range(sides,2*sides))]
    o=mesh(name,rings[0]+rings[1],faces,coll,material,edge)
    for f in o.data.polygons:
        if len(f.vertices)==4: f.use_smooth=True
    return o


def cut(target, tool):
    mod = target.modifiers.new("Фрезеровка", "BOOLEAN")
    mod.solver = "EXACT"
    mod.operation = "DIFFERENCE"
    mod.object = tool
    bpy.context.view_layer.objects.active = target
    bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.data.objects.remove(tool,do_unlink=True)


def empty(name, pos, coll):
    o=obj(name,None,coll)
    o.location=v(pos)
    o.empty_display_type="PLAIN_AXES"
    o.empty_display_size=.018
    return o


def parent(o, root):
    # Parts were built at world coordinates. Retain their pose as a removable set.
    bpy.context.view_layer.update()
    o.parent=root
    o.matrix_parent_inverse=root.matrix_world.inverted()
    return o


def front_text(label,pos,size,coll,material):
    data=bpy.data.curves.new("Гравировка","FONT")
    data.body=label
    data.size=size*.001
    data.align_x="CENTER"
    data.align_y="CENTER"
    o=obj("Маркировка "+label,data,coll,material)
    o.location=v(pos)
    o.rotation_euler.x=math.pi/2
    return o


# Main continuous shell. The weight bay is genuinely hollow from side to side.
bottom, top = 5, H-10
zc = (bottom+top)/2
outer = prof(rect(L-4,top-bottom,RAD),z=zc)
opening = prof(rect(L-4-2*WALL,top-bottom-2*WALL,RAD-WALL),z=zc)
shell = solid("Корпус · непрерывная обечайка",outer,-W/2+2,W/2-2,body,graphite,inside=opening)
# Long-axis end pocket, separate from the dumbbell access.
pocket = box("Вырез торцевого кармана",(-L/2+12,0,268),(145,279,139),body,None,8)
cut(shell,pocket)
# Wheel wells permit the wheels to reach the ground at the opposite end.
for yy in (-112,112):
    cut(shell,box("Выборка под колесо",(L/2-39,yy,17),(90,34,60),body,None))
# Cut the four pockets through the outer side face before rounding the shell edges.
anchors=[]
for sx in (-1,1):
    for sy in (-1,1):
        cx=sx*(L/2-A["pin_from_end"])
        cz=A["pin_above_floor"]
        t=math.radians(sx*A["pocket_tilt_deg"])
        dims=(A["pocket_width"],A["pocket_height"])
        hole=prof(rect(*dims,8),cx,cz,t)
        cut(shell,solid("Выборка кармана",hole,sy*(W/2-A["pocket_depth"]),sy*(W/2+3),body,None))
        name=("лев." if sx<0 else "прав.")+(" перед." if sy<0 else " зад.")
        outer_lip=prof(rect(dims[0]+7,dims[1]+6,11),cx,cz,t)
        lip=solid("Вставка · "+name,outer_lip,sy*(W/2-3),sy*(W/2-.45),mounts,rim,.8,inside=hole)
        cy=sy*(W/2-A["pin_from_outside_face"])
        span=dims[1]/2+3
        axis=Vector((-math.sin(t),0,math.cos(t)))
        center=Vector((cx,cy,cz))
        pin=cylinder("Палец · "+name,center-axis*span,center+axis*span,A["pin_diameter"]/2,mounts,bright,48,.5)
        pin["Координаты центра, мм"]=[cx,cy,cz]
        pin["Статус"]="Проектное допущение, включая диаметр и внутреннее устройство"
        anchors.append(pin)
bevel(shell,2.4)
# Fine moulding follows the aperture, bringing a continuous highlight around the body.
# It is interrupted at each lower corner to leave the mounting recess accessible.
for sy in (-1,1):
    for subset in (opening[:29],opening[32:43],opening[47:]):
        tube("Бортик бокового проёма",[(x,sy*(W/2-2),z) for x,z in subset],1.2,body,inner)

# Wrap the top surface over both ends. Arc centres remain concentric inside the return.
def top_edge(rad, half_span, top_z):
    x0=half_span-rad
    z0=top_z-rad
    raw=[]
    for ctr,angles in [(-x0, range(180,89,-3)),(x0,range(90,-1,-3))]:
        for ang in angles:
            a=math.radians(ang)
            raw.append((ctr+rad*math.cos(a),z0+rad*math.sin(a)))
    return [(raw[0][0],raw[0][1]-4),*raw,(raw[-1][0],raw[-1][1]-4)]
cap_thick=A["top_wrap"]
cap_pts=top_edge(RAD,L/2,H)+list(reversed(top_edge(RAD-cap_thick,L/2-cap_thick,H-cap_thick)))
cap=solid("Поверхность для упражнений · цельный верх",cap_pts,-W/2,W/2,body,skin,4)
for yy in (-1,1):
    trace=top_edge(RAD-11,L/2-11,H-11)
    tube("Кант верхней панели",[(x,yy*(W/2-1.6),z) for x,z in trace],1.0,body,recess)
for xx in (-410,360):
    for yy in (-140,140):
        box("Опорная накладка",(xx,yy,4),(113,41,8),chassis,recess,3)
for yy in (-112,112):
    x,z=L/2-39,A["wheel_diameter"]/2
    cylinder("Транспортный ролик",(x,yy-13,z),(x,yy+13,z),z,chassis,rubber,64,2)
    box("Кожух колеса",(x-1,yy,49),(69,38,7),chassis,inner,2)
    for sgn in (-1,1):
        box("Щека колёсной вилки",(x,yy+sgn*16,34),(28,4,27),chassis,rim,1)
    cylinder("Ось ролика",(x,yy-19,z),(x,yy+19,z),5,chassis,bright,32,.5)

# Opposite face shields the weight storage. Left of the partition is a through-bay.
back = solid("Задняя стенка стойки",prof(rect(717,361,18),x=164,z=224),
             146,160,storage,graphite,2.6)
box("Стойка между ковриком и гантелями",(-174,0,225),(23,315,368),storage,graphite,4)
box("Тыльная стенка кармана лент",(-446,0,233),(10,331,356),storage,inner,3)
box("Дно кармана лент",(-489,0,201),(107,316,10),storage,inner,2)
for yy in (-157,157):
    box("Щека торцевого кармана",(-494,yy,261),(103,14,177),storage,inner,4)
# Small removable knuckle weights clip vertically to each face of a common carrier.
for row,(mass,z) in enumerate(zip(D["knuckle_pairs_kg"],(111,221,331))):
    for side in (-1,1):
        xpos=-402
        yy=side*81
        # Model the finger opening explicitly. Its axis is Y so its shape reads from the bay.
        outer_kn=prof(rect(71-row*4,50-row*3,15),xpos,z)
        inner_kn=prof(rect(36-row*2,16,7),xpos,z)
        kn=solid("Утяжелитель "+str(mass)+" кг · "+str(side),outer_kn,yy-22,yy+22,access,rubber,3.8,inside=inner_kn)
        kn["Масса оригинала, кг"]=mass
        box("Основание держателя утяжелителя",(-423,yy+27,z+4),(47,9,10),storage,inner,2)
        box("Язычок внутри отверстия",(xpos,yy,z+6),(11,52,6),storage,rim,1.3)

# A rolled mat with visible layers and a retaining strap, removable as one object group.
mat_x=-290
base_z=43
r_mat=A["mat_roll_diameter"]/2
root=empty("Коврик · вынуть", (mat_x,0,220),access)
parent(cylinder("Коврик · свёрток",(mat_x,0,base_z),(mat_x,0,389),r_mat,access,rubber,80,2),root)
spiral=[]
for i in range(280):
    a=math.tau*i/64
    r=4+(r_mat-6)*i/279
    spiral.append((mat_x+r*math.cos(a),r*math.sin(a),389))
parent(tube("Слои коврика",spiral,1.15,access,recess),root)
parent(cylinder("Манжета коврика",(mat_x,0,185),(mat_x,0,207),r_mat+1.6,access,recess,80,1),root)
parent(box("Пряжка манжеты",(mat_x,-r_mat-1,196),(23,5,17),access,rim,2),root)

# Two dumbbells per bay, one behind the other, suspended by their upper heads.
rail=A["rail_top"]
thick=A["rail_thickness"]
box("Задняя балка держателя",(164,132,rail-thick/2),(699,33,thick),storage,rim,2)
xs=A["dumbbell_x"]
radii=A["dumbbell_head_radii"]
for i,(mass,x,r) in enumerate(zip(D["dumbbell_pairs_kg"],xs,radii)):
    # Independent fork for each weight pair; the slot remains open at the front.
    for sign in (-1,1):
        xx=x+sign*27
        box("Зубец держателя · "+str(mass),(xx,2,rail-thick/2),(17,255,thick),storage,rim,3)
        box("Полимерная накладка зубца",(xx,-1,rail),(17,249,2),storage,inner,1)
    head_height=42+(r-38)*.7
    grip=105
    topbottom=rail+1
    lowtop=topbottom-grip
    for j,y in enumerate(A["rows_y"]):
        root=empty("Гантель "+str(mass)+" кг · "+("I" if j==0 else "II"),(x,y,rail-45),weights)
        root["Масса оригинала, кг"]=mass
        for label,lo in (("верх",topbottom),("низ",lowtop-head_height)):
            # XY hex head with a broad face towards the hand and the camera.
            xy=[(x+r*math.cos(k*math.tau/6),y+r*math.sin(k*math.tau/6)) for k in range(6)]
            vertices=[(a,b,z) for z in (lo,lo+head_height) for a,b in xy]
            faces=[[k,(k+1)%6,6+(k+1)%6,6+k] for k in range(6)]+[list(range(6)),list(range(6,12))]
            parent(mesh("Шестигранная головка · "+label,vertices,faces,weights,rubber,4.2),root)
            if label=="верх":
                parent(front_text(str(mass).replace(".",","),(x,y-r*math.sqrt(3)/2-.25,lo+head_height*.52),15,weights,ink),root)
                parent(front_text("KG",(x,y-r*math.sqrt(3)/2-.26,lo+head_height*.27),6,weights,ink),root)
        parent(cylinder("Стальной гриф",(x,y,lowtop-1),(x,y,topbottom+1),12.8,weights,steel,48,1),root)
        for k in (-1,1):
            zz=lowtop+grip/2+k*40
            parent(cylinder("Буртик грифа",(x,y,zz-4),(x,y,zz+4),15,weights,bright,48,1),root)
        mid=lowtop+grip/2
        parent(cylinder("Матовая зона хвата",(x,y,mid-27),(x,y,mid+27),13.5,weights,bright,64,1.3),root)

# Packed bands; six separate units, differentiated by colour and a removable parent.
def visibility(o,default):
    for f,state in ((1,default),(39,default),(40,not default)):
        o.hide_render=not state
        o.hide_viewport=not state
        o.keyframe_insert(data_path="hide_render",frame=f)
        o.keyframe_insert(data_path="hide_viewport",frame=f)
for level,bandmat in enumerate((yellow,grey,black)):
    for pair in range(2):
        y=-96+level*77+pair*18
        group=empty("Эспандер на хранении · "+str(level+1)+"."+str(pair+1),(-495,y,273),access)
        # Three loops of one continuous length folded upright in the compartment.
        pts=[]
        for i in range(169):
            t=math.tau*i/56
            pts.append((-530+15*math.cos(t)+i/168*7,y+13*math.cos(t)+.9*math.sin(21*t),270+65*math.sin(t)))
        pts.extend([(-500,y+8,258),(-490,y+3,233),(-484,y,216)])
        coil=parent(tube("Сложенная лента",pts,5.1,access,bandmat),group)
        handle=parent(tube("Петля рукоятки", [(-484,y,216),(-464,y,235),(-461,y,284),(-481,y,298),(-484,y,216)],3.5,access,recess),group)
        if level==0 and pair==0:
            visibility(coil,True)
            visibility(handle,True)

# Functional study. A captive cross pin is reachable through a recessed mouth.
# Optional example: one spring connector around the front left pin, band laid on the floor.
x=-(L/2-A["pin_from_end"])
y0=-(W/2-A["pin_from_outside_face"])
z=A["pin_above_floor"]
clip_y=y0-17
outline=rect(18,43,8)
clip=tube("Карабин · пример зацепления",[(x+dx,clip_y+dy,z) for dx,dy in outline],2.2,demo,bright,True)
cylinder("Муфта защёлки",(x+9,clip_y-6,z),(x+9,clip_y+5,z),3.1,demo,rim,24,.5)
tube("Стропа крепления",[(x-2,clip_y-20,z),(x-5,-223,40),(x-6,-240,30),(x-5,-243,28),(x+5,-238,32),(x+2,clip_y-20,z)],1.9,demo,recess)
tube("Жёлтая лента · рабочий выход",[(x,-240,31),(x-8,-259,21),(x-20,-285,9),(x-29,-308,5),(x-45,-350,5),(x-52,-394,5),(x-48,-445,5),(x-38,-487,5)],4.7,demo,yellow)
tube("Рукоятка · текстильная развилка",[(x-38,-487,5),(x-72,-540,10),(x-10,-547,10),(x-38,-487,5)],3.2,demo,recess)
cylinder("Рукоятка · хват",(x-77,-539.5,11),(x-5,-547.5,11),10.5,demo,rubber,48,2)
for item in demo.objects: visibility(item,False)

# Place the editable origins on each component, retaining removable assemblies.
for group in (body,storage,weights,access,mounts,chassis,demo):
    for o in group.objects:
        if o.type not in {"MESH","CURVE"}: continue
        coords=([p.co.copy() for p in o.data.vertices] if o.type=="MESH" else
                [Vector(p.co[:3]) for sp in o.data.splines for p in sp.points])
        if not coords: continue
        mid=Vector([(min(p[i] for p in coords)+max(p[i] for p in coords))/2 for i in range(3)])
        from mathutils import Matrix
        o.data.transform(Matrix.Translation(-mid))
        o.location+=mid

def camera(name, pos, point, ortho):
    data=bpy.data.cameras.new(name)
    o=obj(name,data,studio)
    o.location=v(pos)
    o.rotation_euler=(v(point)-o.location).to_track_quat("-Z","Y").to_euler()
    data.type="ORTHO"
    data.ortho_scale=ortho*.001
    data.clip_start=.005
    return o

hero=camera("01 · Открытая сторона",(-1520,-2380,1115),(0,0,222),1420)
rear=camera("02 · Обратная сторона и колёса",(1430,2360,930),(0,0,213),1420)
detail=camera("03 · Нижнее крепление",(-865,-870,348),(x+18,-229,65),405)
sidecam=camera("04 · Вид сбоку",(0,-2200,H/2),(0,0,H/2),1340)
endcam=camera("05 · Вид с торца",(-2200,0,H/2),(0,0,H/2),825)
def light(name, pos, power, size, tint):
    data=bpy.data.lights.new(name,"AREA")
    data.energy=power
    data.shape="DISK"
    data.size=size
    data.color=tint
    o=obj(name,data,studio)
    o.location=pos
    o.rotation_euler=(Vector((0,0,.19))-o.location).to_track_quat("-Z","Y").to_euler()
light("Свет · большой рассеиватель",(-1.1,-1.7,2.4),180,1.75,(1,.96,.90))
light("Свет · заполняющий",(1.6,-.9,1.2),120,1.3,(.88,.93,1))
light("Свет · контур",(.4,1.5,2.0),160,1.35,(1,.98,.90))
light("Свет · торец",(-1.45,.45,.85),30,.88,(.96,.97,1))
box("Подиум",(0,0,-12.1),(200000,200000,24),studio,floor_mat,0)
world=bpy.data.worlds.new("Мягкое студийное окружение")
sc.world=world
world.use_nodes=True
world.node_tree.nodes["Background"].inputs[0].default_value=(.48,.50,.53,1)
world.node_tree.nodes["Background"].inputs[1].default_value=.32
sc.render.engine="CYCLES"
sc.cycles.samples=24
sc.cycles.use_denoising=True
sc.render.resolution_x=1440
sc.render.resolution_y=900
sc.render.resolution_percentage=100
sc.render.image_settings.file_format="PNG"
sc.view_settings.view_transform="AgX"
sc.view_settings.exposure=-.72
sc.view_settings.look="AgX - Medium High Contrast"
sc.camera=hero
sc.timeline_markers.new("Хранение · осмотр корпуса",frame=1)
sc.timeline_markers.new("Лёгкая лента подключена",frame=40)
sc["Прототип"]="Technogym Bench DGY100KGNRNR20 · компоновочная реконструкция"
sc["Габарит по каталогу, мм"]=[L,W,H]
sc["Крепления"]="Форма и размер скрытого узла заданы для обсуждения. Кадр 40 — пример подключения."
for name, data in [("Параметры и источники.json",(ROOT/"parameters.json").read_text()),("Прочитать", """Technogym Bench DGY100 · рабочая модель 01
Единицы интерфейса — мм. Продольная ось X. Со стороны гантелей Y отрицателен.
Кадр 1: инвентарь на местах. Кадр 40: у передней левой точки подключён лёгкий эспандер.
Камеры 01–05: открытая сторона, задняя, крепление, две проекции. Камеру для осмотра можно менять в свойствах сцены.
В Outliner гантели, коврик и ленты перемещаются за родительский объект. У пальцев крепления есть координаты в пользовательских свойствах.
Габарит, комплект и видимые функции сверены с Technogym. Карманы, пальцы, защёлка, детали держателя и размеры инвентаря — реконструкция для дизайнерской проработки.
Размеры серийного крепежа, материалы внутри, удержание под нагрузкой и допустимые усилия этого проекта не проверены.
""")]:
    buf=bpy.data.texts.new(name)
    buf.write(data)

sc.frame_set(1)
bpy.context.view_layer.update()
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type=="VIEW_3D":
            space=area.spaces.active
            space.region_3d.view_rotation=hero.rotation_euler.to_quaternion()
            space.region_3d.view_distance=1.6
            space.region_3d.view_location=(0,0,.225)
            space.region_3d.view_perspective="ORTHO"
            space.overlay.show_overlays=False
            space.shading.color_type="MATERIAL"
            space.shading.light="STUDIO"
            space.shading.show_shadows=True
            space.shading.show_cavity=True
            space.shading.cavity_type="WORLD"
# Studio rig stays available to renders but doesn't crowd the modelling viewport.
for o in studio.objects: o.hide_set(True)
bpy.ops.object.select_all(action="DESELECT")
bpy.context.view_layer.objects.active=shell
sc.render.filepath="//renders/open.png"
bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/"bench-study.blend"),compress=True)

def draw(cam, name, frame):
    sc.camera=cam
    sc.frame_set(frame)
    bpy.context.view_layer.update()
    orthographic_sheet=name in {"side","end"}
    studio.objects["Подиум"].hide_render=orthographic_sheet
    sc.render.film_transparent=orthographic_sheet
    sc.render.filepath=str(ROOT/"renders"/(name+".png"))
    bpy.ops.render.render(write_still=True)

if "render" in sys.argv or "preview" in sys.argv:
    (ROOT/"renders").mkdir(exist_ok=True)
    if "preview" in sys.argv:
        sc.render.resolution_percentage=45
        sc.cycles.samples=6
    for cam,name,frame in [(hero,"open",1),(rear,"reverse",1),(detail,"anchor",40),
                           (sidecam,"side",1),(endcam,"end",1)]:
        draw(cam,name,frame)
