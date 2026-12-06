"""Rebuild in a NEW background Blender process:
blender -b -noaudio -P model.py -- --render all
Optional: --render 1,22,46,72,108,122,140 ; --preview uses a smaller image and does not save.
All construction coordinates below are in millimetres. Blender world units are metres.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import bmesh
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("--render", default="")
parser.add_argument("--preview", action="store_true")
args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
if not bpy.app.background:
    raise RuntimeError("Run as a new headless Blender process to preserve open scenes.")
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
P = json.loads((ROOT / "parameters.json").read_text())
B,C,D,H,K,R,F,G = (P[k] for k in ("body","cushions","doors","hatch","carriages","ladder","poses","handrail"))
A=P["human"]; E=P["drive"]
sc.name = "Компактная скамья · v0.3"
sc.unit_settings.system = 'METRIC'
sc.unit_settings.length_unit = 'MILLIMETERS'
mm = 0.001
rad = math.radians
def vec(p):
    return Vector(p) * mm

def collection(name):
    col = bpy.data.collections.new(name)
    sc.collection.children.link(col)
    return col

case, upholstery, hardware, inventory, guides, railgroup, studio, people = [
    collection(n) for n in ("01 · Корпус и фасады", "02 · Сиденье и спинка", "03 · Ступенчатый упор и рама",
                             "04 · Инвентарь", "05 · Каретки и штифты", "06 · Съёмный поручень", "07 · Студия", "08 · Человек и антропометрия")]
col = case
def mesh(name, verts, faces, mat=None):
    data = bpy.data.meshes.new(name)
    data.from_pydata([vec(p) for p in verts], [], faces)
    data.update()
    bm = bmesh.new()
    bm.from_mesh(data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(data)
    bm.free()
    o = bpy.data.objects.new(name, data)
    col.objects.link(o)
    if mat:
        data.materials.append(mat)
    return o

def bevel(o, width, segments=3):
    if width:
        mod = o.modifiers.new("Радиус кромки", 'BEVEL')
        mod.width, mod.segments = width * mm, segments
        mod.limit_method = 'ANGLE'
        mod.harden_normals = True
        mod = o.modifiers.new("Нормали поверхности", 'WEIGHTED_NORMAL')
        mod.keep_sharp = True
    return o

def rr(w, d, radius, count=12):
    r = min(radius, w/2-0.01, d/2-0.01)
    pts = []
    for i, (sx, sy) in enumerate(((1,1),(-1,1),(-1,-1),(1,-1))):
        for j in range(count+1):
            a = (i+j/count)*math.pi/2
            pts.append((sx*(w/2-r)+r*math.cos(a), sy*(d/2-r)+r*math.sin(a)))
    return pts

def loft(name, rings, mat, smooth=False):
    n = len(rings[0])
    faces = [list(reversed(range(n)))]
    for k in range(len(rings)-1):
        for j in range(n):
            a = k*n+j
            b = k*n+(j+1)%n
            faces.append((a,b,b+n,a+n))
    faces.append([n*(len(rings)-1)+j for j in range(n)])
    o = mesh(name, [p for ring in rings for p in ring], faces, mat)
    if smooth:
        for poly in o.data.polygons:
            poly.use_smooth = len(poly.vertices) == 4
    return o

def plate(name, w, d, h, r, pos, mat, edge=0, plane='XY'):
    def coords(u,v,t):
        if plane == 'YZ':
            return (t,u,v)
        if plane == 'XZ':
            return (u,t,v)
        return (u,v,t)
    outline = rr(w,d,r) if r else [(w/2,d/2),(-w/2,d/2),(-w/2,-d/2),(w/2,-d/2)]
    o = loft(name, [[coords(u,v,t) for u,v in outline] for t in (-h/2,h/2)], mat, bool(r))
    o.location = vec(pos)
    return bevel(o,edge)

def box(name, size, pos, mat, edge=0):
    return plate(name,*size,0,pos,mat,edge)

def apply(o, mod):
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.modifier_apply(modifier=mod.name)

def subtract(o, tool):
    mod = o.modifiers.new("Проём", 'BOOLEAN')
    mod.operation, mod.solver, mod.object = 'DIFFERENCE','EXACT',tool
    apply(o,mod)
    bpy.data.objects.remove(tool, do_unlink=True)

def rebase(o, pos):
    p = vec(pos)
    delta = o.location - p
    for v in o.data.vertices:
        v.co += delta
    o.location = p

def child(o,parent):
    bpy.context.view_layer.update()
    world = o.matrix_world.copy()
    o.parent = parent
    o.matrix_world = world
    return o

def line(name, pts, radius, mat, cyclic=False):
    data = bpy.data.curves.new(name, 'CURVE')
    data.dimensions = '3D'
    data.bevel_depth = radius*mm
    data.bevel_resolution = 2
    data.resolution_u = 1
    data.use_fill_caps = True
    spl = data.splines.new('POLY')
    spl.points.add(len(pts)-1)
    for p,co in zip(spl.points,pts):
        p.co = (*vec(co),1)
    spl.use_cyclic_u = cyclic
    o = bpy.data.objects.new(name, data)
    col.objects.link(o)
    data.materials.append(mat)
    return o

def cyl(name, a, b, radius, mat, n=36, edge=0):
    v = Vector(b)-Vector(a)
    circle = [(radius*math.cos(i*2*math.pi/n),radius*math.sin(i*2*math.pi/n)) for i in range(n)]
    o = loft(name,[[(x,y,z) for x,y in circle] for z in (0,v.length)],mat, n>8)
    o.location = vec(a)
    o.rotation_euler = v.to_track_quat('Z','Y').to_euler()
    return bevel(o,edge)

def sphere(name, pos, radius, mat):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64,ring_count=32,radius=radius*mm,location=vec(pos))
    o=bpy.context.object
    o.name=name
    for c in list(o.users_collection):
        c.objects.unlink(o)
    col.objects.link(o)
    o.data.materials.append(mat)
    for p in o.data.polygons:
        p.use_smooth=True
    return o

def plain(name, color, rough=.55, metal=0, emission=False):
    m=bpy.data.materials.new(name)
    m.diffuse_color=(*color,1)
    m.use_nodes=True
    nt=m.node_tree
    bs=nt.nodes.get("Principled BSDF")
    bs.inputs['Base Color'].default_value=(*color,1)
    bs.inputs['Roughness'].default_value=rough
    bs.inputs['Metallic'].default_value=metal
    if emission:
        e=nt.nodes.new("ShaderNodeEmission")
        e.inputs[0].default_value=(*color,1)
        nt.links.new(e.outputs[0],nt.nodes['Material Output'].inputs[0])
    return m

def textured(name, dark, light, grain, rough, bump_mm, fabric=False):
    m=plain(name,light,rough)
    nt=m.node_tree
    nodes,link=nt.nodes,nt.links.new
    bs=nodes.get("Principled BSDF")
    tc=nodes.new("ShaderNodeTexCoord")
    mul=nodes.new("ShaderNodeVectorMath")
    mul.operation='MULTIPLY'
    link(tc.outputs['Object'],mul.inputs[0])
    mul.inputs[1].default_value=grain
    noise=nodes.new("ShaderNodeTexNoise")
    link(mul.outputs[0],noise.inputs[0])
    noise.inputs['Scale'].default_value=1
    noise.inputs['Detail'].default_value=3.5
    noise.inputs['Distortion'].default_value=.22
    ramp=nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position=.24
    ramp.color_ramp.elements[0].color=(*dark,1)
    ramp.color_ramp.elements[1].position=.77
    ramp.color_ramp.elements[1].color=(*light,1)
    link(noise.outputs['Fac'],ramp.inputs[0])
    link(ramp.outputs[0],bs.inputs['Base Color'])
    height=noise.outputs['Fac']
    if fabric:
        bs.inputs['Sheen Weight'].default_value=.12
        waves=[]
        for axis in ['X','Y']:
            w=nodes.new("ShaderNodeTexWave")
            w.bands_direction=axis
            w.inputs['Scale'].default_value=650 if axis=='X' else 810
            w.inputs['Distortion'].default_value=1.6
            link(tc.outputs['Object'],w.inputs[0])
            waves.append(w.outputs['Fac'])
        cross=nodes.new("ShaderNodeMath")
        cross.operation='MULTIPLY'
        for i,out in enumerate(waves):
            link(out,cross.inputs[i])
        height=cross.outputs[0]
        broad=nodes.new("ShaderNodeTexNoise")
        broad.inputs['Scale'].default_value=115
        broad.inputs['Detail'].default_value=2.2
        link(tc.outputs['Object'],broad.inputs[0])
        mottling=nodes.new("ShaderNodeMixRGB")
        mottling.inputs[0].default_value=.29
        link(noise.outputs['Fac'],mottling.inputs[1])
        link(broad.outputs['Fac'],mottling.inputs[2])
        link(mottling.outputs[0],ramp.inputs[0])
        ramp.color_ramp.elements[0].position= .33
        ramp.color_ramp.elements[1].position=.68
    bump=nodes.new("ShaderNodeBump")
    bump.inputs['Strength'].default_value=.19
    bump.inputs['Distance'].default_value=bump_mm*mm
    link(height,bump.inputs['Height'])
    link(bump.outputs[0],bs.inputs['Normal'])
    return m

oak_dark=(.218,.151,.106)
oak_light=(.386,.284,.205)
oak=textured("Дуб · вдоль фасада",oak_dark,oak_light,(2.3,210,270),.55,.18)
endwood=textured("Дуб · вдоль торца",oak_dark,oak_light,(200,2.4,260),.55,.18)
wrap=textured("Дуб · гнутый шпон",(.215,.154,.110),(.355,.265,.196),(106,103,4.2),.54,.18)
inner=textured("Внутренние панели · дуб",(.20,.131,.085),(.36,.25,.16),(3.8,130,220),.61,.14)
linen=textured("Обивка · лён / овсяный",(.175,.129,.100),(.415,.335,.268),(400,470,430),.88,.21,True)
thread=plain("Шов · льняная нить",(.239,.184,.146),.85)
base=plain("Цоколь · тёмная умбра",(.039,.032,.027),.52)
metal=plain("Арматура · дымчатая бронза",(.24,.205,.157),.29,.8)
steel=plain("Шток · сталь",(.49,.49,.45),.26,.9)
rubber=plain("Гантели · графит",(.068,.074,.073),.69)
sage=textured("Коврик · серо-зелёная пена",(.135,.209,.179),(.24,.335,.283),(430,430,480),.82,.14)
ballmat=plain("Мяч · глина",(.43,.226,.155),.69)
stitch=plain("Мяч · шов",(.306,.14,.091),.75)
felt=plain("Ложемент · пробка",(.32,.213,.129),.8)
L,W,T=B["length"],B["depth"],B["case_top"]
X,Y=L/2,W/2
Z0=B["plinth_height"]
wall=B["wall"]
upper = T-D["header_height"]
jamb=X-D["jamb_from_end"]
reveal=D["reveal"]
hz=H["opening_bottom"]
hh=H["opening_height"]
hw=H["opening_width"]
hg=H["panel_gap"]
hingez=hz+hh-hg
cy=H["center_y"]

# Hollow perimeter and two real openings. Mesh remains one editable carcass.
plinth=plate("Цоколь",L-2*B["plinth_inset"],W-2*B["plinth_inset"],Z0,B["corner_radius"]-10,(0,0,Z0/2),base,2.5)
body=plate("Корпус",L,W,T-Z0,B["corner_radius"],(0,0,(T+Z0)/2),wrap)
subtract(body,plate("_полость",L-2*wall,W-2*wall,T-Z0+50,B["corner_radius"]-wall,(0,0,(T+Z0)/2),None))
# omitted front opening
#subtract(body,box("_фасадный проём",(2*jamb,wall+40,upper-Z0+4),(0,-Y+wall/2,(upper+Z0-4)/2),None))
subtract(body,plate("_торцевой проём",hw,hh,wall+40,H["corner_radius"],(X-wall/2,cy,hz+hh/2),None,plane="YZ"))
# The slender front lintel carries the veneer along the grain of the doors.
body.data.materials.clear()
body.data.materials.append(wrap)
body.data.materials.append(oak)
for polygon in body.data.polygons:
    polygon.material_index=0
    if abs(polygon.normal.y) > .999:
        polygon.material_index=1
# Through-ports carry each cable through the fixed side wall on its own level.
for side in (-1,1):
    y=side*Y
    z=E["drum_z"]-E["drum_pitch_radius"]
    subtract(body,cyl("_проход троса",(E["drum_x"],y-35,z),(E["drum_x"],y+35,z),8,None,40))
for side in (-1,1):
    subtract(body,box("_тоннель направляющей",(1030,48,55),(135,side*(Y-7),103),None))
    subtract(body,box("_карман углового шкива",(84,69,34),(E["drum_x"]-E["corner_radius"],side*(Y-1),E["drum_z"]-E["drum_pitch_radius"]),None))
for socket_y in (G["front_y"],G["rear_y"]):
    subtract(body,cyl("_проход стакана поручня",(G['x'],socket_y,G['socket_top']-113),(G['x'],socket_y,T+8),18.6,None,48))
bevel(body,2.6,4)
slab=plate("Дно корпуса",L-2*wall+2,W-2*wall+2,B["bottom_thickness"],B["corner_radius"]-wall,(0,0,Z0+B["bottom_thickness"]/2),inner,1.3)
deck=plate("Дно ниши под спинкой",L-2*wall+2,W-2*wall+2,B["deck_thickness"],B["corner_radius"]-wall,(0,0,B["deck_top"]-B["deck_thickness"]/2),inner)
for socket_y in (G["front_y"],G["rear_y"]):
    subtract(deck,cyl("_проход стакана в настиле",(G["x"],socket_y,270),(G["x"],socket_y,310),18.6,None,48))
bevel(deck,1.2,3)
# Front leaves rotate about their outside front edges.
doors=[]
hatch=plate("Лючок · правый торец",hw-2*hg,hh-2*hg,H["panel_thickness"],H["corner_radius"]-hg,(X-H["panel_thickness"]/2,cy,hz+hh/2),endwood,1.2,plane='YZ')
hatch_axis=X-2.25
rebase(hatch,(hatch_axis,cy,hingez))
seal=line("Лючок · тёмная кромка",[(X-1.6,cy+u,hz+hh/2+v) for u,v in rr(hw-2*hg+.35,hh-2*hg+.35,H["corner_radius"]-hg,16)],.5,base,True)
child(seal,hatch)
# Hinges and small bosses remain attached to their own leaves.
col=hardware
for side,o in zip((-1,1),doors):
    for z in (Z0+58,upper-58):
        x=side*(jamb-reveal/2)
        y=-Y+2.5
        # A common vertical axis and two interleaved hinge leaves.
        cyl("Палец фасадной петли",(x,y,z-15),(x,y,z+15),1.2,steel,24,.25)
        for dz in (-10,10):
            cyl("Неподвижная втулка",(x,y,z+dz-4),(x,y,z+dz+4),2.05,metal,24,.35)
            box("Крепление втулки к стойке",(8,2.4,6),(x+side*3.4,y+1,z+dz),metal,.5)
        child(cyl("Втулка на дверце",(x,y,z-5),(x,y,z+5),2.05,metal,24,.35),o)
        child(box("Крепление втулки к дверце",(8,2.4,7),(x-side*3.4,y+1,z),metal,.45),o)
for sign in (-1,1):
    y=cy+sign*(hw/2-26)
    cyl("Палец верхней петли",(hatch_axis,y-13,hingez),(hatch_axis,y+13,hingez),1.3,steel,24,.25)
    for dy in (-9,9):
        cyl("Неподвижная втулка лючка",(hatch_axis,y+dy-3,hingez),(hatch_axis,y+dy+3,hingez),2,metal,24,.25)
        box("Опора оси в торце",(2.4,5,8),(hatch_axis-1,y+dy,hingez+3.4),metal,.4)
    child(cyl("Втулка створки",(hatch_axis,y-4,hingez),(hatch_axis,y+4,hingez),2,metal,24,.25),hatch)
    child(box("Крепление втулки к лючку",(2.4,6,8),(hatch_axis-1,y,hingez-3.4),metal,.4),hatch)
col=upholstery
padD=W-2*C["edge_inset"]
start=-X+C["edge_inset"]
seatL=C["seat_length"]
back_start=start+seatL+C["joint_gap"]
backL=X-C["back_end_margin"]-back_start
pivot=(back_start,0,T+C["pivot_height_above_case"])
def cushion(name, x0, length):
    center=x0+length/2
    rings=[]
    # Section through the upholstery: tapered skirt, convex shoulder, gently crowned top.
    for z, inset in ((0,13),(.035,8),(.11,4),(.26,1),(.48,0),(.62,1.3),(.77,4.7),(.87,10),(.94,21),(.982,43),(1,65)):
        rings.append([(x,y,z*C["height"]) for x,y in rr(length-2*inset,padD-2*inset,max(12,C["corner_radius"]-inset*.55),20)])
    o=loft(name,rings,linen,True)
    o.location=vec((center,0,T))
    seam= line(name+" · втачной кант",[(center+x,y,T+.34*C["height"]) for x,y in rr(length-.9,padD-.9,C["corner_radius"],26)],1.05,thread,True)
    panel=plate(name+" · основание",length-26,padD-26,C["board_thickness"],C["corner_radius"]-11,(center,0,T-C["board_thickness"]/2),inner,2)
    if x0==back_start:
        rebase(o,pivot)
    child(seam,o)
    child(panel,o)
    return o
seat=cushion("Сиденье · регулируемое",start,seatL)
back=cushion("Спинка · подъёмная",back_start,backL)

col=case
rest_z=T-C["board_thickness"]
for title,x in (("Опора сиденья",start+seatL*.45),("Опора спинки",back_start+backL*.83)):
    for side in (-1,1):
        block_top=rest_z-3
        y=side*(W/2-wall-22)
        box(title,(48,30,block_top-B["deck_top"]),(x,y,(block_top+B["deck_top"])/2),inner,2)
        box(title+" · демпфер",(42,26,3),(x,y,rest_z-1.5),rubber,.7)

col=hardware
def pin_target(name, pos):
    o=bpy.data.objects.new(name,None)
    col.objects.link(o)
    o.empty_display_type='SPHERE'
    o.empty_display_size=.006
    o.location=vec(pos)
    return o

bpy.context.preferences.edit.keyframe_new_interpolation_type='CONSTANT'
graphite=plain("Рама · графитовый порошок",(.060,.074,.076),.39,.56)
brass=plain("Органы регулировки · медь",(.52,.208,.072),.37,.52)
gripmat=textured("Зона хвата · тёплый силикон",(.175,.112,.076),(.230,.155,.095),(400,400,430),.75,.12)
webbing=plain("Стропа · шалфей",(.123,.205,.157),.88)
railmetal=plain("Направляющая · сатинированная сталь",(.25,.275,.27),.37,.79)
def driven(owner, prop, index, obj, key, expression):
    fc=owner.driver_add(prop) if index is None else owner.driver_add(prop,index)
    d=fc.driver
    d.type='SCRIPTED'
    var=d.variables.new()
    var.name='a'
    var.type='SINGLE_PROP'
    var.targets[0].id=obj
    var.targets[0].data_path='["'+key+'"]'
    d.expression=expression

def poses(o,key,numbers):
    for frame,n in zip(F.values(),numbers,strict=True):
        o[key]=n
        o.keyframe_insert(data_path='["'+key+'"]',frame=frame)
def visible_at(o,frames):
    expr=' and '.join('frame != %d'%f for f in frames)
    for prop in ('hide_render','hide_viewport'):
        fc=o.driver_add(prop)
        fc.driver.expression=expr
def show_group(objects, keys):
    for o in objects:
        visible_at(o,[F[k] for k in keys])
def rect_beam(name,a,b,width,depth,mat):
    axis=Vector(b)-Vector(a)
    o=box(name,(width,depth,axis.length),(0,0,axis.length/2),mat,2)
    rebase(o,(0,0,0))
    o.location=vec(a)
    o.rotation_euler=axis.to_track_quat('Z','Y').to_euler()
    return o
def profile(name,points,y,t,mat,edge=.7):
    n=len(points)
    vs=[(x,y+dy,z) for dy in (-t/2,t/2) for x,z in points]
    faces=[tuple(range(n)),tuple(range(n,2*n))]
    faces.extend((i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n))
    return bevel(mesh(name,vs,faces,mat),edge)
def tube_yz(name,x,y1,y2,top,bottom,r,bend,mat):
    pts=[(x,y1,bottom),(x,y1,top-bend)]
    for j in range(1,17):
        t=math.pi*j/32
        pts.append((x,y1+bend-bend*math.cos(t),top-bend+bend*math.sin(t)))
    pts.append((x,y2-bend,top))
    for j in range(1,17):
        t=math.pi*j/32
        pts.append((x,y2-bend+bend*math.sin(t),top-bend+bend*math.cos(t)))
    pts.append((x,y2,bottom))
    return line(name,pts,r,mat)

# Four discrete, fully seated poses. The transverse foot stays on the steel chassis.
angles=R["angles_deg"]
rotations=[55 if k not in ("closed","storage","rail","dimensions") else 0 for k in F]
back["Угол, град"]=40
back.id_properties_ui("Угол, град").update(description="Положения пазов: 0, 25, 40, 55°. Промежуточный угол не считается зафиксированным.",min=0,max=55)
poses(back,"Угол, град",rotations)
driven(back,'rotation_euler',1,back,"Угол, град","-a*pi/180")
def ladder_coords(a):
    s,c=math.sin(rad(a)),math.cos(rad(a))
    tx=pivot[0]+R["upper_pin_x"]*c+R["upper_pin_below_hinge"]*s
    tz=pivot[2]+R["upper_pin_x"]*s-R["upper_pin_below_hinge"]*c
    return tx,tz,tx+math.sqrt(R["bar_length"]**2-(tz-R["bar_z"])**2)
stations=sorted(ladder_coords(a)[2] for a in angles)
r=R['bar_radius']
zbar=R['bar_z']
top=zbar+19
bottom=B['deck_top']+3
rrad=r+.45
notches=[(stations[0]-37,top)]
for x in stations:
    notches.extend([(x-16,top),(x-rrad,zbar+.45)])
    for i in range(1,25):
        t=math.pi+math.pi*i/24
        notches.append((x+rrad*math.cos(t),zbar+.45+rrad*math.sin(t)))
    notches.append((x+16,top))
notches.append((stations[-1]+37,top))
outline=[(notches[0][0],bottom),(notches[-1][0],bottom)]+list(reversed(notches))
def hollow_posts_slot(o, cx,y,width,depth):
    subtract(o,box("_проход рамы",(width,depth,45),(cx,y,B["deck_top"]-4),None))

# Welcomed loads have a continuous path from rack and cushion hinge to the base.
fixedhinges=[]
for side in (-1,1):
    y=side*R['rail_y']
    hollow_posts_slot(deck,128,y,985,28)
    box("Лонжерон внутренней рамы",(984,26,38),(128,y,bottom-19),graphite,2)
    for xx in (-337,594):
        low=Z0+B["bottom_thickness"]
        high=bottom-37
        box("Стойка рамы",(30,26,high-low),(xx,y,(high+low)/2),graphite,2)
        box("Пята стойки",(51,47,5),(xx,y,low+2),railmetal,1)
    # Steel hinge tower and moving blade sit on the same longitudinal beam as the rack.
    xx=pivot[0]
    profile("Стойка оси спинки",[(xx-37,bottom),(xx+4,bottom),(xx+8,pivot[2]-8),(xx+5,pivot[2]+6),(xx-9,pivot[2]+8),(xx-25,pivot[2]-15)],y,6,graphite)
    blade=profile("Подвижная щека главной оси",[(xx-6,pivot[2]-6),(xx+4,pivot[2]+6),(xx+42,rest_z+1),(xx+25,rest_z-2)],y-side*7,6,graphite)
    # Model the moving hardware in its neutral pose before enabling the driver.
    fixedhinges.append(blade)
    cyl("Ось шарнира спинки",(xx,y-10,pivot[2]),(xx,y+10,pivot[2]),6.7,steel,28,.5)
    profile("Гребёнка с четырьмя пазами",outline,y,10,railmetal)
    for xx in (notches[0][0]+11,notches[-1][0]-11):
        cyl("Крепёж гребёнки",(xx,y-6,bottom+9),(xx,y+6,bottom+9),4,brass,24,.4)
# Neutral pose for parenting. All local offsets are defined once.
sc.frame_set(F['closed'])
for o in fixedhinges:
    child(o,back)
foot=pin_target("Поперечина · центр",(0,0,zbar))
# Use measured pad angle so the inverse kinematics also follow manual edits.
xx=R['upper_pin_x']; zz=R['upper_pin_below_hinge']
tx=f"({pivot[0]}+{xx}*cos(a*pi/180)+{zz}*sin(a*pi/180))"
dz=f"({pivot[2]-zbar}+{xx}*sin(a*pi/180)-{zz}*cos(a*pi/180))"
driven(foot,'location',0,back,"Угол, град",f"({tx}+sqrt({R['bar_length']}**2-{dz}**2))/1000")
bpy.context.view_layer.update()
footx=ladder_coords(0)[2]
axle=cyl("Поперечина, опирается на обе гребёнки",(footx,-175,zbar),(footx,175,zbar),r,railmetal,56,.5)
child(axle,foot)
for side in (-1,1):
    zaxis=T-(R['upper_pin_below_hinge']-C["pivot_height_above_case"])
    tx=pivot[0]+R['upper_pin_x']
    y=side*R['arm_y']
    tip=child(pin_target("Верхняя ось раскоса",(tx,y,zaxis)),back)
    target=child(pin_target("Нижняя ось раскоса",(footx,y,zbar)),foot)
    upper_axle=cyl("Палец раскоса",(tx,y-14,zaxis),(tx,y+14,zaxis),7,steel,32,.5)
    child(upper_axle,back)
    for offset in (-11,11):
        cheek=plate("Проушина под основанием спинки",42,30,4,7,(tx,y+offset,zaxis+8),graphite,1,plane='XZ')
        child(cheek,back)
    arm=box("Жёсткий раскос · "+("передний" if side<0 else "задний"),(25,15,R["bar_length"]),(0,0,R["bar_length"]/2),graphite,2.4)
    rebase(arm,(0,0,0))
    arm.parent=tip
    aim=arm.constraints.new('DAMPED_TRACK')
    aim.target=target
    aim.track_axis='TRACK_Z'
    knob=cyl("Торец поперечины",(footx,side*170,zbar),(footx,side*177,zbar),12,brass,44,1)
    child(knob,foot)
# The rear-side handle gives a hand a dedicated place to lift the unloaded pad.
handle_x=back_start+855
child(line("Хват для подъёма спинки",[(handle_x-56,214,rest_z),(handle_x-56,231,rest_z-17),(handle_x-48,235,rest_z-22),(handle_x+48,235,rest_z-22),(handle_x+56,231,rest_z-17),(handle_x+56,214,rest_z)],5.5,graphite),back)

# Removable handrail. Fixed sockets are actually hollow and terminate at the base.
col=railgroup
gx,gy1,gy2,gz=G["x"],G["front_y"],G["rear_y"],G["grip_z"]
gs=G['socket_top']; radius=G['tube_diameter']/2
hand=pin_target("Поручень · съёмный узел",(gx,(gy1+gy2)/2,gs))
bar=tube_yz("Поручень · гнутая П-образная труба",gx,gy1,gy2,gz,gs-G['insert_depth'],radius,41,graphite)
child(bar,hand)
child(cyl("Мягкая зона хвата",(gx,gy1+43,gz),(gx,gy2-43,gz),radius+2,gripmat,56,1.8),hand)
def sleeve(name,x,y,z0,z1,outer,inner_radius,mat):
    n=48
    rings=[[(x+r*math.cos(i*math.tau/n),y+r*math.sin(i*math.tau/n),z) for i in range(n)] for r,z in ((outer,z0),(outer,z1),(inner_radius,z1),(inner_radius,z0))]
    faces=[(j*n+i,j*n+(i+1)%n,((j+1)%4)*n+(i+1)%n,((j+1)%4)*n+i) for j in range(4) for i in range(n)]
    return bevel(mesh(name,[v for ring in rings for v in ring],faces,mat),.7,2)
# Common end cap, real flush socket bores symmetrical about the centre plane.
cap=plate("Торец · единая накладка с гнёздами",48,W-34,13,16,(X-25,0,T-6.5),endwood)
for y in (gy1,gy2):
    subtract(cap,cyl("_гнездо",(gx,y,T-22),(gx,y,T+8),18.6,None,48))
    sleeve("Утопленное гнездо",gx,y,gs-110,gs,18.3,radius+1.6,graphite)
    plug=cyl("Заглушка заподлицо",(gx,y,T-3.5),(gx,y,T-.1),17.3,endwood,48,.5)
    bracket=box("Внутренний кронштейн гнезда",(53,50,8),(gx-6,y,gs-86),graphite)
    subtract(bracket,cyl("_круглый вырез кронштейна",(gx,y,gs-95),(gx,y,gs-77),18.4,None,48))
    bevel(bracket,1.3,3)
    cyl("Донная опора стойки",(gx,y,gs-113),(gx,y,gs-110),18.2,graphite,48,.5)
bevel(cap,1.3,3)
rig_parts=[hand,*hand.children_recursive]
for o in rig_parts:
    o.hide_viewport=True
    o.hide_render=True
# Two independent indexed carriages. Pull knobs and the actual guide holes are separate parts.
col=guides
slides=[]
first,pitch=K['first_x'],K['pitch']
positions=[first+i*pitch for i in range(K['stations'])]
rx=(positions[0]+positions[-1])/2
rl=positions[-1]-positions[0]+120
for side in (-1,1):
    y=side*K['rail_y']; rz=K['rail_z']
    rail=box("Направляющая с отверстиями · "+("перед" if side<0 else "тыл"),(rl,10,26),(rx,y,rz),railmetal)
    for x in positions:
        subtract(rail,cyl("_отверстие штифта",(x,y-8,rz),(x,y+8,rz),4,None,32))
    bevel(rail,.8)
    for x in (rx-rl/2+8,rx+rl/2-8):
        box("Опора направляющей",(18,20,31),(x,side*(K['rail_y']-11),rz),graphite,2)
    root=pin_target("Каретка · "+("передняя" if side<0 else "задняя"),(first,y,rz))
    slides.append(root)
    o=box("Ползун с каналом",(66,28,44),(first,y,rz),graphite)
    subtract(o,box("_канал направляющей",(76,12,28),(first,y,rz),None))
    subtract(o,cyl("_канал штифта",(first,y-22,rz),(first,y+22,rz),3.7,None,24))
    bevel(o,2)
    child(o,root)
    pin=cyl("Выдвижной штифт",(first,y-side*5,rz),(first,y+side*23,rz),3.5,steel,28,.4)
    child(pin,root)
    knob=cyl("Рифлёная ручка штифта",(first,y+side*20,rz),(first,y+side*32,rz),9,brass,40,1.1)
    child(knob,pin)
    root["Позиция 0–8"]=0
    root.id_properties_ui("Позиция 0–8").update(min=0,max=8)
    poses(root,"Позиция 0–8",[8 if k=="adjust" else 0 for k in F])
    driven(root,'location',0,root,"Позиция 0–8",f"({first}+a*{pitch})/1000")
    # Optional, directly editable pin withdrawal in the Blender item properties.
    pin["Выход штифта, мм"]=0.0
    pin.id_properties_ui("Выход штифта, мм").update(min=0,max=18)
    base_y=pin.location.y
    driven(pin,'location',1,pin,"Выход штифта, мм",f"{base_y}+({side}*a)/1000")

# Degrees and lengths in this generator are in the design file's coordinates (mm).
from mathutils import Matrix, Quaternion
import csv
V=Vector
def mode_hide(o,expr):
    for prop in ("hide_render","hide_viewport"):
        o.driver_remove(prop)
        o.driver_add(prop).driver.expression=expr
def prop_pose(o,key,values):
    poses(o,key,[values(k) for k in F])
def parts_since(c,old): return set(c.objects)-old

# Seat hinge at rear of the short pad. Index plates and a fixed cross-pin are modelled.
col=hardware
sx=start+seatL-5; sz=T+28
seatpivot=pin_target("Сиденье · ось у стыка",(sx,0,sz))
child(seat,seatpivot)
seatkey="Наклон сиденья, град"
seatpivot[seatkey]=0
prop_pose(seatpivot,seatkey,lambda k: 0 if k in ('closed','storage','rail','dimensions') else 10 if k=='adjust' else 6)
driven(seatpivot,'rotation_euler',1,seatpivot,seatkey,"a*pi/180")
sc.frame_set(F['closed'])
seat_holes=[]
def rotate_xz(x,z,deg):
    a=rad(deg)
    return (x*math.cos(a)+z*math.sin(a),-x*math.sin(a)+z*math.cos(a))
for sign in (-1,1):
    y=sign*115
    cyl("Ось сиденья",(sx,y-13,sz),(sx,y+13,sz),6,steel,28,.4)
    profile("Опора оси сиденья",[(sx-19,294),(sx+8,294),(sx+7,sz+4),(sx-4,sz+8),(sx-20,sz-16)],y,6,graphite)
    tab=profile("Ушко сиденья",[(sx-48,rest_z+1),(sx-2,sz+7),(sx+6,sz+1),(sx-27,rest_z-1)],y+sign*7,5,graphite)
    child(tab,seatpivot)
    px,pz=-226,-57
    # Inverse rotation gives the individual bores on the moving, pad-mounted plate.
    local=[rotate_xz(px,pz,-a) for a in C['seat_angles_deg']]
    low=min(z for x,z in local)-10
    sec=profile("Сектор сиденья · три отверстия",[(sx-260,rest_z),(sx-200,rest_z),(sx-195,sz+low),(sx-243,sz+low)],y,8,railmetal,0)
    for x,z in local:
        subtract(sec,cyl("_отверстие фиксатора",(sx+x,y-7,sz+z),(sx+x,y+7,sz+z),4.6,None,32))
    bevel(sec,1)
    child(sec,seatpivot)
    cor=(sx+px,sz+pz)
    for dd in (-7.5,7.5):
        profile("Вилка фиксатора",[(cor[0]-13,294),(cor[0]+13,294),(cor[0]+9,cor[1]+6),(cor[0]-9,cor[1]+6)],y+dd,4,graphite)
    cyl("Палец наклона сиденья",(cor[0],y-14,cor[1]),(cor[0],y+14,cor[1]),4,brass,28,.5)
    seat_holes.append((sign,cor,local))
# A closed cassette and a shallow, blind accessory pocket isolate the drive from normal access.
col=case
cup_x=644; cup_w=215
linerbase=box("Кассета хвата · дно",(262,cup_w+6,5),(cup_x,0,209),inner,1.5)
for y in (-1,1):
    box("Кассета хвата · боковина",(262,5,64),(cup_x,y*(cup_w/2+1),241.5),inner,1)
box("Кассета хвата · потолок",(262,cup_w+6,5),(cup_x,0,275.5),inner,1)
box("Кассета хвата · глухая спинка",(6,cup_w+8,70),(cup_x-130,0,242.5),inner,1)
tray=plate("Кассета · выдвижной лоток",244,205,5,6,(641,0,215),inner,1)
tray["Ход, мм"]=0.0
prop_pose(tray,"Ход, мм",lambda k:185 if k=='storage' else 0)
driven(tray,'location',0,tray,"Ход, мм","(641+a)/1000")
for k,f in F.items():
    hatch.rotation_euler.y=rad(-H['opening_deg'] if k=='storage' else 0)
    hatch.keyframe_insert(data_path='rotation_euler',index=1,frame=f)
sc.frame_set(F['closed'])
# Independent channels. Sheave grooves are axisymmetric with their local spindle along Z.
motorcol=collection("09 · Приводы и питание")
cablescol=collection("10 · Два непрерывных троса")
labelscol=collection("11 · Размеры и обозначения")
drivec=plain("Привод · тёмная эмаль",(.075,.118,.123),.38,.58)
lightmetal=plain("Шкивы · титан",(.32,.33,.31),.35,.72)
warm=plain("Канал А · оранжевый",(.85,.214,.052),.57)
cool=plain("Канал Б · бирюза",(.034,.38,.43),.52)
def spindle(name,radii,mat):
    rings=[[(rr*math.cos(i*math.tau/64),rr*math.sin(i*math.tau/64),zz) for i in range(64)] for rr,zz in radii]
    return loft(name,rings,mat,True)
def make_sheave(name,r):
    return spindle(name,[(r+3,-6),(r+3,-3.3),(r-1.6,-1.7),(r-2,0),(r-1.6,1.7),(r+3,3.3),(r+3,6)],lightmetal)
def orient(x,y,z):
    return Matrix((V(x),V(y),V(z))).transposed().to_quaternion()
def transform_key(o,pos,q,f):
    o.location=vec(pos); o.rotation_mode='QUATERNION'
    o.rotation_quaternion=q
    o.keyframe_insert(data_path="location",frame=f)
    o.keyframe_insert(data_path="rotation_quaternion",frame=f)
def xyz_cyl(name,x,y,z,length,r,mat):
    return cyl(name,(x-length/2,y,z),(x+length/2,y,z),r,mat,56,.7)
dx,dy,dz=(E[k] for k in ("drum_x","drum_y","drum_z"))
rd,rc,rs=(E[k] for k in ("drum_pitch_radius","corner_radius","swivel_radius"))
lane=E["lane_abs_y"]; zl=dz-rd
eq=[]; covers=[]
col=motorcol
for sign,mat in ((-1,warm),(1,cool)):
    y=sign*dy
    box("Опорная станина мотор-кассеты",(414,117,7),(521,y,89),graphite,2)
    for xx in (385,709):
        box("Опора подшипника",(14,79,51),(xx,y,117),drivec,4)
        xyz_cyl("Подшипник барабана",xx,y,dz,15,21,lightmetal)
    xyz_cyl("Бесщёточный двигатель",439,y,dz,134,48,drivec)
    for xx in range(381,504,13):
        xyz_cyl("Ребро охлаждения мотора",xx,y,dz,3.5,50,drivec)
    xyz_cyl("Энкодер на оси",361,y,dz,16,30,lightmetal)
    xyz_cyl("Вал и шлицевая муфта",553,y,dz,110,10,steel)
    drum=pin_target("Барабан · "+("А" if sign<0 else "Б"),(dx,y,dz))
    for name,x,ln,dradius,ma in (("Шпуля",602,91,rd-2,graphite),("Реборда",555,3,rd+6,lightmetal),("Реборда",649,3,rd+6,lightmetal),("Метка намотки",650,2.4,8,mat)):
        if name=="Метка намотки":
            piece=xyz_cyl(name,x,y,dz+21,ln,dradius,ma)
        else:
            piece=sleeve(name,0,0,-ln/2,ln/2,dradius,11.4,ma)
            piece.rotation_euler.y=rad(90)
            piece.location=vec((x,y,dz))
        child(piece,drum)
    collar=sleeve("Ступица под скользящие шлицы",0,0,-7,7,12.5,9.7,graphite)
    collar.rotation_euler.y=rad(90);collar.location=vec((557,y,dz))
    child(collar,drum)
    # Fixed lead screw on one side and splined torque shaft on the other.
    # The thread hand is mirrored between the otherwise symmetric channels.
    xyz_cyl("Неподвижный ходовой винт",670,y,dz,86,8,steel)
    thread=[]
    for j in range(321):
        rev=j/18
        theta=-sign*rev*math.tau
        thread.append((629+E["groove_pitch_mm"]*rev,y+8.7*math.sin(theta),dz+8.7*math.cos(theta)))
    line("Резьба осевой укладки",thread,1.1,lightmetal)
    nut=sleeve("Гайка осевой укладки",0,0,-6,6,13,9.3,graphite)
    nut.rotation_euler.y=rad(90);nut.location=vec((650,y,dz));child(nut,drum)
    # A level-winding traverse lets a fixed outlet stay tangent as turns peel off.
    xyz_cyl("Направляющая осевого хода",600,y+sign*48,dz-14,138,4,steel)
    cv=box("Сервисный кожух мотор-кассеты",(414,117,115),(521,y,146),drivec)
    subtract(cv,box("_внутри кожуха",(409,112,117),(521,y,142),None))
    subtract(cv,cyl("_проход из кожуха",(dx,y-85,zl),(dx,y+85,zl),7,None,40))
    bevel(cv,1.4,3)
    covers.append(cv)
    fc=(dx-rc,sign*(lane-rc),zl)
    fixed=make_sheave("Стационарный отводной шкив",rc)
    fixed.location=vec(fc)
    cyl("Шпиндель отводного шкива",(fc[0],fc[1],zl-10),(fc[0],fc[1],zl+10),5,brass,32,.7)
    box("Консоль шкива к раме",(55,60,5),(fc[0],sign*(lane-41),zl-9),graphite,2)
    # The carriage passes the continuous lower lip outboard of the metalwork.
    box("Профиль защитного желоба",(995,8,4),(136,sign*(lane+12),zl-13),graphite,1)
    # The press wheels are carried on the rail, independently of spool motion.
    ex=V((1,0,0))
    wheel=make_sheave("Поворотный шкив · "+("А" if sign<0 else "Б"),rs)
    assembly=pin_target("Поворотная вилка · "+str(sign),(0,0,0))
    for t in (-1,1):
        # Local wheel centre is zero, incoming swivel axis lies one pitch radius below it.
        cheek=profile("Щека поворотного блока", [(-11,-9),(6,-12),(33,-rs-2),(45,-rs-2),(45,-rs+6),(16,7),(-8,8)],t*9,3,graphite)
        # Remap XZ profile into the sheave local XY plane.
        for vert in cheek.data.vertices:
            x0,y0,z0=vert.co;vert.co=(x0,z0,-y0)
        child(cheek,assembly)
    child(cyl("Ось поворотного шкива",(0,0,-12),(0,0,12),4.6,brass,24,.4),assembly)
    bracket=box("Каретка · вынос блока",(28,47,8),(K['first_x']+40,sign*(lane-19),zl-12),graphite,2)
    child(bracket,slides[0 if sign<0 else 1])
    bearing=sleeve("Втулка поворотной вилки",0,0,-6,6,9,5.5,lightmetal)
    bearing.rotation_euler.y=rad(90)
    bearing.location=vec((K['first_x']+40,sign*lane,zl))
    child(bearing,slides[0 if sign<0 else 1])
    # Unified internal and external route including both tangent arcs.
    def blank_curve(name,n,radius,ma):
        o=line(name,[(0,0,0)]*n,radius,ma)
        return o
    oldcol=col
    col=cablescol
    live=blank_curve("Рабочий трос · "+("А" if sign<0 else "Б"),1+1+25+1+25+1,E["cable_radius"],mat)
    wound=blank_curve("Намотка · "+("А" if sign<0 else "Б"),361,E['cable_radius'],mat)
    col=oldcol
    eq.append((sign,mat,drum,wheel,assembly,live,wound))
# Single common controller inside fixed technical bay. Accumulation and thermal limits open.
box("Силовая электроника и контроллер",(215,165,71),(135,0,124),drivec,6)
for x in range(56,224,13):
    box("Радиатор электроники",(4,150,12),(x,0,164),railmetal,1.5)
for sign in (-1,1):
    line("Жгут низковольтной части",[(232,sign*24,126),(293,sign*24,126),(322,sign*dy,126),(359,sign*dy,139)],3.3,graphite)
box("Отсек источника питания",(223,147,72),(-113,0,124),graphite,6)
line("Питание контроллера",[(-5,0,137),(28,0,137)],4,graphite)
# Normal view: an inner lid hides equipment even with both cushions raised.
col=case
lid=plate("Сплошной внутренний экран",L-2*wall+1,W-2*wall+1,7,B["corner_radius"]-wall,(0,0,368),inner)
for sign in (-1,1):
    subtract(lid,plate("_щель кинематики",970,77,24,17,(132,sign*137,368),None))
    subtract(lid,plate("_щель сектора",263,35,24,9,(sx-140,sign*115,368),None))
    subtract(lid,box("_окно шарнира",(64,44,26),(sx,sign*116,368),None))
    # Back cushion bumpers rise through the deck.
    for xx in (start+seatL*.45,back_start+backL*.83):
        subtract(lid,box("_под демпфер",(52,34,25),(xx,sign*(W/2-wall-22),368),None))
for socket_y in (G["front_y"],G["rear_y"]):
    subtract(lid,cyl("_проход стакана в экране",(G["x"],socket_y,350),(G["x"],socket_y,385),18.6,None,48))
bevel(lid,1)
for sign in (-1,1):
    col=hardware
    y=sign*323
    base=(-442,sign*277,362)
    pole=pin_target("Ось парковочной скобы",base)
    hinge=cyl("Ось складной парковки",(-442,sign*269,362),(-442,sign*285,362),6,graphite,24,.4)
    branch=line("Откидная парковочная скоба", [base,(-442,y,381),(-442,y,448),(-452,y,457)],4,graphite)
    saddle=line("Ложемент хвата",[(-481,y,470),(-476,y,459),(-430,y,459),(-425,y,470)],4,gripmat)
    child(branch,pole);child(saddle,pole)
    for k,f in F.items():
        pole.rotation_euler.y=rad(90 if k in ('closed','storage','rail','dimensions') else 0)
        pole.keyframe_insert(data_path="rotation_euler",index=1,frame=f)
    col=motorcol
    cv=plate("Защита углового ролика",81,77,3,14,(dx-rc,sign*(lane-rc),zl+11),graphite,1)
    covers.append(cv)
# Replace old deep open storage with flat textile grip samples in the blind pocket.
col=inventory
for i in range(2):
    x=600+i*89
    strap=line("Сменная мягкая петля",[(x+32*math.cos(j*math.tau/56),-3+75*math.sin(j*math.tau/56),222+i*2) for j in range(56)],3.5,webbing,True)
    child(strap,tray)


# One explicit reference anthropometry, one set of rigid links for every pose.
col=people
skin=plain("Манекен · тёплая глина",(.51,.369,.27),.75)
shirt=plain("Манекен · шалфейный трикотаж",(.135,.275,.248),.82)
pants=plain("Манекен · тёмная ткань",(.101,.144,.146),.83)
shoes=plain("Манекен · обувь",(.277,.242,.193),.69)
hair=plain("Манекен · волосы",(.15,.115,.091),.75)
s=A['stature_mm']/A['reference_mm']
M={k:v*s for k,v in A['reference_segments_mm'].items()}
assert abs(sum(M[k] for k in ('sole_to_ankle','lower_leg','thigh','hip_to_shoulder','shoulder_to_vertex'))-A['stature_mm'])<.01
# Each link is authored once and rigidly transformed, without pose-dependent scaling.
rig=pin_target("Манекен · антропометрия",(0,0,0))
for k,v in M.items():rig[k]=v
rig["Рост, мм"]=A['stature_mm']
def blob(name,p,rx,ry,rz,ma):
    o=sphere(name,p,1,ma)
    for v in o.data.vertices:
        x,y,z=v.co;v.co=(x*rx,y*ry,z*rz)
    return o
def linksolid(name,length,rx,ry,ma,distal=.72):
    rings=[]
    for f,factor in ((-.012,.45),(.012,.83),(.07,1),(.28,1.04),(.58,.98),(.89,.94),(.98,.85),(1.012,.43)):
        r=(1+(distal-1)*f)*factor
        rings.append([(r*rx*math.cos(i*math.tau/32),r*ry*math.sin(i*math.tau/32),f*length) for i in range(32)])
    return loft(name,rings,ma,True)
def shell(name,profile,ma):
    return loft(name,[[(offset+rx*math.cos(j*math.tau/48),ry*math.sin(j*math.tau/48),z) for j in range(48)] for z,rx,ry,offset in profile],ma,True)
def body_axes(up):
    up=V(up).normalized()
    y=V((0,1,0))
    return orient(y.cross(up).normalized(),y,up)
torso=shell("Туловище · от таза до плеч",[(f*M['hip_to_shoulder'],d*M['chest_depth']/2,w*M['chest_breadth']/2,0) for f,d,w in ((-.09,.77,.70),(.01,.94,.79),(.23,.82,.73),(.53,.96,.93),(.77,1,1),(.93,.90,.96),(1,.65,.76),(1.02,.52,.52))],shirt)
pelvis=blob("Таз", (0,0,0),92*s,M['hip_breadth']/2,80*s,pants)
neck=linksolid("Шея",94*s,46*s,46*s,skin,.87)
hh=M['head_height']; hw=M['head_width']
head=shell("Голова",[(f*hh,rx*hw,ry*hw,ofs*s) for f,rx,ry,ofs in ((0,.17,.13,-13),(.035,.32,.28,-13),(.19,.46,.41,-4),(.38,.57,.49,0),(.62,.59,.50,2),(.83,.51,.46,4),(.96,.30,.29,5),(1,.025,.02,6))],skin)
haircap=shell("Волосы",[(f*hh,rx*hw,ry*hw,ofs*s) for f,rx,ry,ofs in ((.66,.58,.497,5),(.82,.525,.47,4),(.96,.305,.30,5),(1,.025,.02,6))],hair)
child(haircap,head)
child(blob("Профиль лица",(-83*s,0,hh*.42),15*s,15*s,19*s,skin),head)
arms={}; legs={}; handles={}
for sign in (-1,1):
    side='А' if sign<0 else 'Б'
    col=people
    ua=linksolid("Плечо · "+side,M['upper_arm'],52*s,54*s,shirt,.72)
    fa=linksolid("Предплечье · "+side,M['forearm'],40*s,38*s,skin,.60)
    palm=pin_target("Кисть · "+side,(0,0,0))
    child(blob("Ладонь · "+side,(0,0,48*s),44*s,22*s,52*s,skin),palm)
    # Four finger chains curl around the grip, extend in the measurement pose.
    fingers=[]
    for i,fx in enumerate((-28,-10,9,26)):
        lv=(82-i*3)*s
        finger=linksolid("Пальцы · "+side+str(i),lv,8*s,8*s,skin,.73)
        fingers.append((finger,fx*s,lv))
    thumb=linksolid("Большой палец · "+side,52*s,11*s,10*s,skin,.75)
    arms[sign]=(ua,fa,palm,fingers,thumb)
    thigh=linksolid("Бедро · "+side,M['thigh'],82*s,76*s,pants,.68)
    shin=linksolid("Голень · "+side,M['lower_leg'],52*s,54*s,pants,.60)
    foot=shell("Стопа в обуви · "+side,[(z*s,fx*M['foot_length']/2,fy*M['foot_width']/2,-M['foot_length']*.24) for z,fx,fy in ((0,.96,.91),(7,1,1),(24,.985,1),(48,.91,.94),(65,.72,.83),(84,.36,.72))],shoes)
    legs[sign]=(thigh,shin,foot)
    col=inventory
    h=pin_target("Рабочая рукоять · "+side,(0,0,0))
    child(cyl("Цилиндрический хват · "+side,(-50,0,0),(50,0,0),12.5,rubber,40,1.5),h)
    child(line("Вилка рукояти · "+side,[(-51,0,0),(-51,0,-12),(-44,0,-26),(0,0,-61),(44,0,-26),(51,0,-12),(51,0,0)],3.6,webbing),h)
    child(line("Карабин · "+side,[(6*math.cos(j*math.tau/36),0,-66+8*math.sin(j*math.tau/36)) for j in range(36)],2.3,brass,True),h)
    handles[sign]=h
def sm(t):
    t=min(1,max(0,t))
    return t*t*(3-2*t)
def lerp(a,b,t):
    return V(a).lerp(V(b),t)
def ik(shoulder,wrist,pole):
    axis=wrist-shoulder; d=axis.length
    l1,l2=M['upper_arm'],M['forearm']
    if not abs(l1-l2)<d<l1+l2:
        raise ValueError(f"Unreachable arm target at {d:.1f} mm, limit {l1+l2:.1f}")
    n=axis.normalized(); v=V(pole)-n*V(pole).dot(n)
    d1=(l1*l1-l2*l2+d*d)/(2*d)
    return shoulder+n*d1+v.normalized()*math.sqrt(l1*l1-d1*d1)
def human_pose(f,sign):
    standing=f==140
    a=rad(55); up=V((math.cos(a),0,math.sin(a)))
    if standing:
        hip=V((0,0,M['sole_to_ankle']+M['lower_leg']+M['thigh']))
        up=V((0,0,1))
    else:
        z=T+C['height']+74*s+7
        offset=28+92*s
        hip=V((pivot[0]+((z-pivot[2])*math.cos(a)-offset)/math.sin(a),0,z))
    shmid=hip+up*M['hip_to_shoulder']
    sh=shmid+V((0,sign*M['shoulder_joint_span']/2,0))
    hj=hip+V((0,sign*M['hip_joint_span']/2,0))
    if standing:
        knee=hj+V((0,0,-M['thigh']));ank=knee+V((0,0,-M['lower_leg']))
        elbow=sh+V((0,0,-M['upper_arm'])); wrist=elbow+V((0,0,-M['forearm']))
        handdir=V((0,0,-1)); grip=wrist+handdir*M['wrist_to_grip']
    else:
        kz=M['sole_to_ankle']+M['lower_leg']-12*s
        knee=hj+V((-math.sqrt(M['thigh']**2-(kz-hj.z)**2-(16*s)**2),sign*16*s,kz-hj.z))
        az=M['sole_to_ankle']
        ank=knee+V((-math.sqrt(M['lower_leg']**2-(kz-az)**2),0,az-kz))
        dock=V((-453,sign*323,473))
        lap=hip+V((-244*s,sign*133*s,94*s))
        rack=sh+V((-119*s,sign*155*s,88*s))
        lock=sh+V((-127*s,sign*117*s,625*s))
        if f<=22: grip=lerp(lap,dock,sm((f-1)/21))
        elif f<=46:grip=lerp(dock,rack,sm((f-22)/24))
        elif f<=72:grip=lerp(rack,lock,sm((f-46)/26))
        else:grip=lerp(lock,rack,sm((f-72)/24))
        handdir=V((-.70,sign*.13,.702)).normalized()
        # At pick-up the fingers reach downwards; the wrist rolls as the handles are lifted.
        lower=V((-.72,sign*.24,-.65)).normalized()
        t=sm((f-22)/22)
        handdir=lerp(lower,handdir,t).normalized()
        wrist=grip-handdir*M['wrist_to_grip']
        elbow=ik(sh,wrist,(.42,sign*.83,-1))
    return hip,up,shmid,sh,elbow,wrist,handdir,grip,hj,knee,ank
def route(sign,cx,eye):
    # The swivel axis is the incoming line. The final arc is tangent to the handle segment.
    i=V((cx,sign*lane,zl))
    ex=V((1,0,0))
    u=V((0,eye.y-i.y,eye.z-i.z)).normalized()
    c=i+rs*u
    v=eye-c
    lo,hi=0.0,math.pi
    for _ in range(34):
        a=(lo+hi)/2
        n=-u*math.cos(a)-ex*math.sin(a)
        if v.dot(n)<rs:lo=a
        else:hi=a
    beta=(lo+hi)/2
    arc=[c-rs*(u*math.cos(beta*j/25)+ex*math.sin(beta*j/25)) for j in range(1,26)]
    fixed=[V((dx-rc+rc*math.cos(math.pi*j/50),sign*(lane-rc+rc*math.sin(math.pi*j/50)),zl)) for j in range(1,26)]
    pts=[V((dx,sign*dy,zl)),V((dx,sign*(lane-rc),zl)),*fixed,i,*arc,eye]
    length=lane-rc-dy+rc*math.pi/2+(dx-rc-cx)+rs*beta+(eye-arc[-1]).length
    return pts,length,c,orient(ex,u,ex.cross(u))
def keys_curve(o,coords,f):
    if not o.data.shape_keys:
        o.shape_key_add(name="Основа")
        o.data.shape_keys.use_relative=False
    b=o.shape_key_add(name=f"Кадр {f:03d}",from_mix=False)
    b.interpolation='KEY_LINEAR'
    for k,p in zip(b.data,coords,strict=True): k.co=vec(p)
    keys=o.data.shape_keys
    keys.eval_time=b.frame
    keys.keyframe_insert(data_path='eval_time',frame=f)
def handle_basis(up):
    z=V(up).normalized()
    x=V((1,0,0))-z*z.x
    x.normalize()
    return orient(x,z.cross(x).normalized(),z)
def pose_link(o,a,b,f):
    transform_key(o,a,(b-a).to_track_quat('Z','Y'),f)
def vkey(o,pos,f):
    o.location=vec(pos);o.keyframe_insert(data_path='location',frame=f)
def cue_curve(spline_obj):
    spline_obj.data.resolution_u=1
# Replace long single finger placeholders with three fixed phalanges per finger.
col=people
for sign,(ua,fa,palm,fs,thumb) in arms.items():
    real=[]
    for idx,(o,fx,ln) in enumerate(fs):
        bpy.data.objects.remove(o,do_unlink=True)
        bones=[linksolid("Фаланга %d.%d"%(idx+1,j+1),ln*r,7.4*s,7.1*s,skin,.84) for j,r in enumerate((.38,.34,.28))]
        real.append((bones,fx,ln))
    arms[sign]=(ua,fa,palm,real,thumb)
bpy.context.preferences.edit.keyframe_new_interpolation_type='LINEAR'
samples=list(range(1,97))+[107,108,114,115,121,122,127,128,139,140]
lengths=[]; obs={}
for f in samples:
    # Outside the press sequence the motor inspection and storage scenes use static poses.
    technical=107<=f<=121
    storage=122<=f<=139
    hold=22 if technical or storage else min(96,f)
    if f==140:hold=140
    indices=8 if 115<=f<=121 else 0
    cx=positions[indices]
    for channel in eq:
        sign,ma,drum,wheel,assembly,live,wound=channel
        hip,up,shmid,sh,elbow,wrist,handdir,grip,hj,knee,ank=human_pose(hold,sign)
        if sign==-1:
            transform_key(torso,hip,body_axes(up),f)
            transform_key(pelvis,hip,Quaternion(),f)
            hbase=shmid+up*(M['shoulder_to_vertex']-hh)
            pose_link(neck,shmid,hbase+V((0,0,21*s)),f)
            transform_key(head,hbase,Quaternion(),f)
        ua,fa,palm,fs,thumb=arms[sign]
        pose_link(ua,sh,elbow,f);pose_link(fa,elbow,wrist,f)
        hq=handle_basis(handdir)
        transform_key(palm,wrist,hq,f)
        bend=sm((f-14)/8) if f<140 else 0
        for bones,fx,ln in fs:
            pos=wrist+hq@V((fx,7*s,103*s))
            for o,ratio,closedvec in zip(bones,(.38,.34,.28),((0,.93,-.36),(0,-.23,-.973),(0,-.94,.34))):
                axis=lerp((0,0,1),closedvec,bend).normalized()
                nxt=pos+hq@axis*(ln*ratio)
                pose_link(o,pos,nxt,f);pos=nxt
        tbase=wrist+hq@V((sign*34*s,-4*s,44*s))
        pose_link(thumb,tbase,tbase+hq@V((sign*13*s,28*s,40*s)),f)
        a,b,shoe=legs[sign];pose_link(a,hj,knee,f);pose_link(b,knee,ank,f)
        vkey(shoe,(ank.x,ank.y,0),f)
        g=V((-453,sign*323,473)) if f<=22 else grip
        if technical:g=V((cx-53,sign*(lane+25),241))
        loc=V((cx,sign*lane,zl))
        q=handle_basis(g-loc)
        if storage:
            gp=V((610 if sign<0 else 716,0,232))
            gp.x+=185 if f in (122,127) else 0
            transform_key(handles[sign],gp,Quaternion((1,0,0),rad(90)),f)
            eye=loc+V((-37,sign*12,60))
        else:
            transform_key(handles[sign],g,q,f)
            eye=g+q@V((0,0,-74))
        pts,ln,center,wq=route(sign,cx,eye)
        keys_curve(live,pts,f)
        transform_key(wheel,center,wq,f)
        transform_key(assembly,center,wq,f)
        groove_pitch=E['groove_pitch_mm']; per_turn=math.hypot(math.tau*rd,groove_pitch)
        turns=(E['installed_cable_mm']-ln)/per_turn
        if not 2.0<turns<E['drum_face_mm']/groove_pitch-1:raise ValueError((f,turns,ln))
        coil=[]
        for j in range(361):
            n=turns*j/360; a=n*math.tau
            coil.append(V((dx-groove_pitch*n,sign*(dy-rd*math.sin(a)),dz-rd*math.cos(a))))
        keys_curve(wound,coil,f)
        # Axial displacement keeps the dead end on the arbor, the outlet plane stays fixed.
        drum.location.x=(dx+72-groove_pitch*turns)*mm
        drum.rotation_mode='XYZ';drum.rotation_euler.x=-sign*turns*math.tau
        drum.keyframe_insert(data_path='location',index=0,frame=f)
        drum.keyframe_insert(data_path='rotation_euler',index=0,frame=f)
        if sign==-1:
            lengths.append(dict(frame=f,route_mm=round(ln,2),turns_on_drum=round(turns,3)))
            obs[f]=(sh,elbow,wrist,g,eye)
# Diagnostic role visibility is confined to the technical index at the end of the timeline.
for o in people.objects:mode_hide(o,"frame > 96 and frame < 140")
for c in (case,upholstery,railgroup):
    for o in c.objects:
        if o in rig_parts:
            mode_hide(o,"frame < 132 or frame >= 140")
            continue
        if o.name.startswith("Заглушка заподлицо"):
            mode_hide(o,"(frame >= 108 and frame < 122) or frame >= 132")
            continue
        mode_hide(o,"(frame >= 108 and frame < 122) or frame >= 140")
for o in hardware.objects:
    if o.type not in ('MESH','CURVE'):continue
    mode_hide(o,"(frame >= 108 and frame < 122) or frame >= 140")
for o in guides.objects:
    if o.type not in ('MESH','CURVE'):continue
    mode_hide(o,"frame >= 140")
for o in list(inventory.objects)+list(cablescol.objects)+list(motorcol.objects):
    if o.type not in ('MESH','CURVE') :continue
    mode_hide(o,"(frame >= 108 and frame < 122) or frame >= 140" if o in covers or o.name.startswith('Сменная мягкая петля') else "frame >= 140")
# Switch technical view at the same instant as the carriage presets.
for root in slides:
    root.animation_data_clear()
    prop_pose(root,"Позиция 0–8",lambda k:8 if k=='adjust' else 0)
    driven(root,'location',0,root,"Позиция 0–8",f"({first}+a*{pitch})/1000")
    # Keep carriages locked at selected stations between the separate inspection poses.
    for layer in root.animation_data.action.layers:
        for st in layer.strips:
            for bag in st.channelbags:
                for fc in bag.fcurves:
                    for kp in fc.keyframe_points:kp.interpolation='CONSTANT'

col=studio
def camera(name,target,azimuth,elevation,scale):
    data=bpy.data.cameras.new(name)
    o=bpy.data.objects.new(name,data)
    col.objects.link(o)
    a,e=rad(azimuth),rad(elevation)
    aim=Vector((math.sin(a)*math.cos(e),-math.cos(a)*math.cos(e),math.sin(e)))
    o.location=vec(target)+aim*5
    o.rotation_euler=(-aim).to_track_quat('-Z','Y').to_euler()
    data.type='ORTHO'
    data.ortho_scale=scale*mm
    return o
hero=camera("01 · Двуручный жим",(-60,0,757),-42,12,3350)
tech=camera("02 · Раскрытый привод",(152,0,156),11,55,1950)
access=camera("03 · Кассета с рукоятками",(700,0,236),66,22,1210)
closed_cam=camera("04 · Симметричный торец",(350,0,296),57,16,1970)
railcam=camera("06 · Съёмный поручень",(100,0,470),51,15,2120)
dimcam=camera("05 · Антропометрия",(0,-570*s,900*s),-90,0,3640*s)
for key,title,cam in (('reach','Руки на бёдрах',hero),('take','Обе кисти взяли рукоятки',hero),('rack','У плеч',hero),('press','Верхняя точка',hero),('return','Возврат к плечам',hero),('drive','Снятый кожух · позиция 1',tech),('adjust','Снятый кожух · позиция 9',tech),('storage','Компактная кассета',access),('closed','Закрытые панели',closed_cam),('rail','Поручень в гнёздах',railcam),('dimensions',f'Размеры {A["stature_mm"]} мм',dimcam)):
    sc.timeline_markers.new(title,frame=F[key]).camera=cam
sc.camera=hero
floor=plain("Студия · тёплый гипс",(.60,.54,.49),.86)
ground=box("Студийный пол",(200000,200000,12),(0,0,-6.2),floor)
def area(name, xyz, target, power, size, tint):
    data=bpy.data.lights.new(name,'AREA')
    o=bpy.data.objects.new(name,data)
    col.objects.link(o)
    o.location=vec(xyz)
    o.rotation_euler=(vec(target)-o.location).to_track_quat('-Z','Y').to_euler()
    data.energy=power
    data.shape='DISK'
    data.size=size*mm
    data.color=tint
    return o
area("Большой софтбокс",(-1650,-2200,2700),(0,0,200),146,1930,(1,.957,.90))
area("Заполнение справа",(1650,-1070,1780),(200,0,170),57,1650,(.94,.97,1))
inside_light=area("Свет внутрь открытого отсека",(-290,-1340,590),(5,0,195),34,1220,(1,.96,.91))
inside_light.data.driver_add("energy").driver.expression="28 if frame>=108 and frame<=127 else 0"
area("Свет по контуру",(-100,1900,2600),(0,0,220),152,1900,(1,.955,.89))
world=bpy.data.worlds.new("Студийный свет")
sc.world=world
world.use_nodes=True
world.node_tree.nodes["Background"].inputs[0].default_value=(.82,.82,.84,1)
world.node_tree.nodes["Background"].inputs[1].default_value=.235
sc.render.engine='CYCLES'
sc.cycles.samples=48
sc.cycles.use_denoising=True
sc.cycles.max_bounces=6
sc.cycles.transparent_max_bounces=3
sc.render.resolution_x=1640
sc.render.resolution_y=970
sc.render.resolution_percentage=100
sc.render.image_settings.file_format='PNG'
sc.render.image_settings.color_mode='RGB'
sc.view_settings.view_transform='AgX'
sc.view_settings.look='AgX - Medium High Contrast'
sc.view_settings.exposure=-.25
col=labelscol
ink=plain("Чертёж · тёмная печать",(.044,.075,.075),emission=True)
accent=plain("Чертёж · акцент",(.06,.26,.23),emission=True)
paper=plain("Чертёж · бумага",(.90,.895,.854),emission=True)
rust=plain("Чертёж · терракота",(.46,.13,.044),emission=True)
fonts={}
for k,n in (("normal","Arial.ttf"),("bold","Arial Bold.ttf")):
    f=Path("/System/Library/Fonts/Supplemental")/n
    fonts[k]=bpy.data.fonts.load(str(f)) if f.exists() else bpy.data.fonts[0]
def screen_text(cam,txt,x,y,size,hide,ma=ink,bold=False):
    data=bpy.data.curves.new(txt,'FONT')
    data.body=txt;data.size=size*mm;data.font=fonts['bold' if bold else 'normal'];data.materials.append(ma)
    o=bpy.data.objects.new(txt,data);col.objects.link(o);o.parent=cam
    o.location=vec((x,y,-2700));mode_hide(o,hide)
    return o
def screen_line(cam,name,pts,ma,width,hide):
    o=line(name,[(x,y,-2702) for x,y in pts],width,ma)
    o.parent=cam;mode_hide(o,hide)
    return o
def proj(cam,p):
    return cam.rotation_euler.to_quaternion().inverted()@(V(p)-cam.location/mm)
mechhide="frame < 108 or frame >= 122"
screen_text(tech,"Два независимых канала", -886,463,69,mechhide,ink,True)
screen_text(tech,"Вид сверху   /   панели сняты", 131,469,34,mechhide)
screen_line(tech,"Линия заголовка",[(-885,367),(884,367)],accent,1,mechhide)
def pointer(txt,world,offset,ma,hidden=mechhide):
    p=proj(tech,world); end=(p.x+offset[0],p.y+offset[1])
    screen_line(tech,txt,[(p.x,p.y),end,(end[0]+22,end[1])],ma,1.4,hidden)
    screen_text(tech,txt,end[0]+27,end[1]-8,32,hidden,ma,True)
for station,hidden in ((positions[0],"frame < 108 or frame >= 115"),(positions[-1],"frame < 115 or frame >= 122")):
    pointer("Каретка со штифтом",(station,-K['rail_y'],K['rail_z']),(-112,83),ink,hidden)
pointer("Двигатель",(430,66,156),(-90,192),ink)
pointer("Барабан",(607,66,164),(48,172),ink)
pointer("Отводной ролик",(601,-273,111),(74,-83),ink)
pointer("Контроллер",(135,0,165),(-185,-121),ink)
screen_text(tech,"A  /  ближняя рука", -885,-402,38,mechhide,rust,True)
screen_text(tech,"Б  /  дальняя рука", -424,-402,38,mechhide,accent,True)
screen_text(tech,"Путь троса  ·  барабан  →  отводной ролик  →  продольный канал  →  поворотная каретка  →  хват", -885,-474,31,mechhide)
# A true orthographic front view. Dimensions refer to the geometry of this mannequin.
dimhide="frame < 140"
off=-570*s
def dimlabel(txt,x,y,size=34,bold=False,ma=ink):
    return screen_text(dimcam,txt,x*s,(y-900)*s,size*s,dimhide,ma,bold)
def dimline(name,pts,ma=accent):
    return screen_line(dimcam,name,[(x*s,(y-900)*s) for x,y in pts],ma,1.7*s,dimhide)
def dimvertical(name,x,z0,z1,caption):
    dimline(name,[(x,z0),(x,z1)])
    for z in (z0,z1):dimline(name,[(x-13,z-8),(x+13,z+8)])
    dimlabel(caption,x+19,(z0+z1)/2+7,44,True,accent)
dimlabel("Манекен   /   рост %d мм"%round(A['stature_mm']),-1680,1860,67,True)
dimlabel("Проектные пропорции одного взрослого. Размеры в миллиметрах.",-1680,1788,36)
# Place the title away from the head, above the standing model.
for q in list(labelscol.objects):
    if q.name.startswith(("Манекен   /","Проектные пропорции")):
        q.location.y+=30*s*mm
baseline=-570
dimvertical("Рост",baseline-535,0,1800,"%d"%round(A['stature_mm']))
dimline("Пол",[(baseline-580,0),(baseline+295,0)])
dimline("Макушка",[(baseline-545,1800),(baseline-10,1800)])
shz=1800-A['reference_segments_mm']['shoulder_to_vertex']
hipz=sum(A['reference_segments_mm'][k] for k in ('sole_to_ankle','lower_leg','thigh'))
for z,x,title in ((shz,baseline+340,"Плечо"),(hipz,baseline+340,"Таз"),(539,baseline+340,"Колено"),(84,baseline+340,"Голеностоп")):
    dimline(title,[(baseline+98,z),(x,z)])
    dimlabel(title+'  '+str(round(z*s)),x+15,z-8,34)
dimlabel("Размеры по ориентирам",284,1665,51,True)
names=[("Плечо: сустав – локоть","upper_arm"),("Предплечье: локоть – запястье","forearm"),("Кисть целиком, раскрытая","hand"),("Запястье – середина хвата","wrist_to_grip"),("Бедро: таз – колено","thigh"),("Голень: колено – голеностоп","lower_leg"),("Стопа: длина / ширина","foot_length"),("Таз – середина плеч","hip_to_shoulder"),("Между плечевыми суставами","shoulder_joint_span"),("Между тазобедренными суставами","hip_joint_span"),("Ширина таза / грудной клетки","hip_breadth"),("Глубина грудной клетки","chest_depth"),("Голова: высота / ширина","head_height")]
for i,(label,key) in enumerate(names):
    z=1552-i*94
    suffix={'foot_length':'foot_width','hip_breadth':'chest_breadth','head_height':'head_width'}.get(key)
    val=str(round(M[key]))+("  /  "+str(round(M[suffix])) if suffix else "")
    dimlabel(label,284,z,39);dimlabel(val,1385,z,43,True,accent)
dimlabel("Те же сегменты используются при захвате, жиме и возврате.",284,224,31)
dimlabel("Исходный размер для пересборки: stature_mm.",284,164,31)
# A bright backdrop behind the standing proxy (the annotation itself lives in the .blend).
backdrop=box("Фон размерного вида",(8,8000*s,4000*s),(870,0,1400*s),paper)
mode_hide(backdrop,dimhide)
for o in studio.objects:
    if o==ground:mode_hide(o,"frame >= 140")
# Save the dimension scene as an independently openable file with the same human geometry.
dimscene=bpy.data.scenes.new("Манекен · размерный вид")
for c in (people,studio,labelscol):dimscene.collection.children.link(c)
dimscene.world=sc.world;dimscene.render.engine='CYCLES';dimscene.cycles.samples=24
dimscene.camera=dimcam;dimscene.unit_settings.system='METRIC';dimscene.unit_settings.length_unit='MILLIMETERS'
dimscene.render.resolution_x=sc.render.resolution_x;dimscene.render.resolution_y=sc.render.resolution_y
dimscene.render.resolution_percentage=100
dimscene.frame_start=140;dimscene.frame_end=140;dimscene.frame_set(140)
sc.render.fps=24; sc.frame_start=1; sc.frame_end=140
sc["Версия"]="v0.3 · жим и электромеханическая компоновка"
sc["Основание"]="Внешний габарит и принцип VOLTRA I служат ориентиром. Своя компоновка, паспортная сила не назначена."
sc["Размеры"]="parameters.json → human.stature_mm. Изменение роста и пересборка масштабируют все сегменты; руки решаются двухзвенной кинематикой, стопы установлены на полу."
sc["Трос"]="Постоянная длина канала 4240 мм, включая внутренний путь, свободную ветвь и остаток на однослойном барабане."
docs={"Параметры.json":json.dumps(P,ensure_ascii=False,indent=2),"Кинематика.json":json.dumps(lengths,ensure_ascii=False,indent=2),"Как смотреть":"Кадры 1–22: захват, 46: у плеч, 72: жим, 96: возврат. 108: внутренности, 115: дальнее положение кареток, 122: доступ к рукояткам, 128: торец в закрытом виде, 132: установленный поручень, 140: размеры стоя. Рабочий угол сиденья 6°, спинки 55°. На кадре 115 у сиденья включено положение 10°. Анимация движения рассчитана для указанных положений, изменение параметров тела требует пересборки."}
for name,value in docs.items():bpy.data.texts.new(name).write(value)
sc.frame_set(46);sc.camera=hero
for screen in bpy.data.screens:
    for area_ui in screen.areas:
        if area_ui.type=='VIEW_3D':
            space=area_ui.spaces.active;space.region_3d.view_rotation=hero.rotation_euler.to_quaternion()
            space.region_3d.view_location=(0,0,.7);space.region_3d.view_distance=3
            space.region_3d.view_perspective='CAMERA';space.region_3d.view_camera_zoom=2
            space.overlay.show_overlays=False;space.shading.color_type='MATERIAL';space.clip_start=.001
bpy.ops.object.select_all(action='DESELECT')
bpy.context.preferences.filepaths.save_version=0
sc.render.filepath="//renders/"
if not args.preview:
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/"compact-bench-v0.3.blend"),compress=True)
    bpy.context.window.scene=dimscene
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/"human-dimensions.blend"),copy=True,compress=True)
    bpy.context.window.scene=sc
    sc.frame_set(F['rack']);sc.camera=hero
    with (ROOT/'human-dimensions.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f,delimiter=';');writer.writerow(("Ориентир","мм"))
        for k,v in {"stature":A["stature_mm"],**M}.items():writer.writerow((k,round(v,2)))
if args.render:
    cycles=bpy.context.preferences.addons['cycles'].preferences
    try:
        cycles.compute_device_type='METAL';cycles.refresh_devices()
        dev=[d for d in cycles.devices if d.type=='METAL']
        if dev:
            for d in cycles.devices:d.use=d in dev
            sc.cycles.device='GPU'
    except (TypeError,RuntimeError):pass
    fs=list(F.values()) if args.render=="all" else [int(f) for f in args.render.split(',')]
    out=ROOT/('review' if args.preview else 'renders');out.mkdir(exist_ok=True)
    for idx in fs:
        sc.frame_set(idx)
        sc.render.resolution_percentage=48 if args.preview else 100
        sc.cycles.samples=10 if args.preview else 36
        sc.render.filepath=str(out/(f"{idx:03d}-"+next((k for k,v in F.items() if v==idx),'motion')+".png"))
        bpy.ops.render.render(write_still=True)
