import sys,json,math
from pathlib import Path
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
root=Path(bpy.data.filepath).parent
sys.path.insert(0,str(Path.home()/".agents/skills/blender-modeler/scripts"))
import check_geometry
P=json.loads((root/"parameters.json").read_text())
D,A=P["manufacturer"],P["study"]
sc=bpy.context.scene
sc.frame_set(1)
bpy.context.view_layer.update()
parts=[o for c in bpy.data.collections if c.name[:2] in ("01","02","03","04","05","06") for o in c.objects if o.type=="MESH" or o.type=="CURVE"]
shell=next(o for o in parts if o.name.startswith("Корпус ·"))
cap=next(o for o in parts if o.name.startswith("Поверхность для"))
pads=[o for o in parts if o.name.startswith("Опорная накладка")]
core=[shell,cap,*pads]
spec={"units":"mm","overall":{"dims":[D["length"],D["width"],D["height"]],"tol":.2},"contact_tolerance":1.0,
      "parts":{cap.name:{"attached_to":[shell.name]},**{o.name:{"attached_to":[shell.name]} for o in pads}}}
rep=check_geometry.run(spec=spec,names=[o.name for o in core],verbose=False)
assembly=check_geometry.run(spec={"units":"mm","contact_tolerance":1.1},names=[o.name for o in parts],verbose=False)
assert not assembly["errors"],assembly["errors"]
print("Core geometry",rep["errors"])
assert not rep["errors"],rep["errors"]
dg=bpy.context.evaluated_depsgraph_get()
lo=[1e6]*3;hi=[-1e6]*3
for o in parts:
    ob=o.evaluated_get(dg);mesh=ob.to_mesh()
    for vx in mesh.vertices:
        p=ob.matrix_world@vx.co
        for i in range(3): lo[i]=min(lo[i],p[i]*1000);hi[i]=max(hi[i],p[i]*1000)
    ob.to_mesh_clear()
bounds=[round(hi[i]-lo[i],2) for i in range(3)]
print("Product",bounds)
assert all(abs(i-j)<.25 for i,j in zip(bounds,[D["length"],D["width"],D["height"]]))
def ray(o,start,direction):
    e=o.evaluated_get(dg);m=e.matrix_world
    h,l,n,f=e.ray_cast(m.inverted()@(Vector(start)*.001),m.to_3x3().inverted()@Vector(direction))
    return (m@l)*1000 if h else None
pins=[o for o in parts if o.name.startswith("Палец ·")]
assert len(pins)==4
depths=[]
for pin in pins:
    x,y,z=pin["Координаты центра, мм"]
    sy=1 if y>0 else -1
    sx=1 if x>0 else -1
    assert (pin.matrix_world.translation*1000-Vector((x,y,z))).length<.01
    axis=Vector((-math.sin(math.radians(sx*A["pocket_tilt_deg"])),0,math.cos(math.radians(sx*A["pocket_tilt_deg"]))))
    # Cast through the mouth at two points beside the pin, and across the pin itself.
    for sign in (-1,1):
        p=(x+sign*10,sy*(D["width"]/2+5),z+sign*10*math.tan(math.radians(sx*A["pocket_tilt_deg"])))
        hit=ray(shell,p,(0,-sy,0));assert hit is not None
        depth=D["width"]/2-abs(hit.y); assert abs(depth-A["pocket_depth"])<.1,depth
        depths.append(round(depth,2))
    hits=[ray(pin,(x,sy*(D["width"]/2+5),z),(0,-sy,0)),ray(pin,(x,0,z),(0,sy,0))]
    assert all(pt is not None for pt in hits)
    assert abs(abs(hits[0].y-hits[1].y)-A["pin_diameter"])<.1
    for end in (-1,1):
        point=Vector((x,y,z))
        contact=ray(shell,point,axis*end)
        assert contact is not None and (contact-point).length <=A["pocket_height"]/2+3.1
weights=[o for o in sc.objects if o.type=="EMPTY" and "Масса оригинала, кг" in o]
assert sorted(o["Масса оригинала, кг"] for o in weights)==sorted(D["dumbbell_pairs_kg"]*2)
# Both tines must support each upper head. Check the actual evaluated faces.
tines=[o for o in parts if o.name.startswith("Полимерная накладка")]
support_gaps=[]
for o in weights:
    top=next(c for c in o.children if c.name.startswith("Шестигранная головка · верх"))
    for sgn in (-1,1):
        x,y,_=o.location*1000
        start=(x+27*sgn,y,A["rail_top"]-12)
        head=ray(top,start,(0,0,1))
        surfaces=[ray(t,(start[0],y,A["rail_top"]+4),(0,0,-1)) for t in tines]
        contacts=[r for r in surfaces if r is not None]
        assert head is not None and len(contacts)==1
        support_gaps.append(round(head.z-contacts[0].z,3))
assert max(abs(i) for i in support_gaps)<.1,support_gaps
demo=bpy.data.collections["07 · Пример подключения · кадр 40"]
assert all(o.hide_render for o in demo.objects)
sc.frame_set(40)
assert all(not o.hide_render for o in demo.objects)
sc.frame_set(1)
report={"file":Path(bpy.data.filepath).name,"unit":"mm","bbox":bounds,
        "core_spec_errors":rep["errors"],"contact_errors":assembly["errors"],"pin_centres":[list(o["Координаты центра, мм"]) for o in pins],
        "pocket_depth_at_two_points_each":depths,"dumbbells":len(weights),"rail_contact_gaps":support_gaps,
        "demo_frames":[1,40],"external_dependencies":list(bpy.utils.blend_paths(absolute=True,packed=False)),
        "scope":"Геометрия без нагрузки. Прочность креплений и упругие свойства лент не проверялись."}
(root/"review"/"verification.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
print(json.dumps(report,ensure_ascii=False))
