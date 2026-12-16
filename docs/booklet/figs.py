import numpy as np, json, dataclasses
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from uavrt_sim.models import tworay, antenna, blend, cover, geometry
from uavrt_sim.models.link import Link
from uavrt_sim.models.scenario import load_scenario
from uavrt_sim.models.types import GeoPoint, Attitude

plt.rcParams.update({"font.size":8,"axes.titlesize":8,"axes.labelsize":8,"legend.fontsize":7,
  "xtick.labelsize":7,"ytick.labelsize":7,"figure.dpi":150,"lines.linewidth":1.2,
  "font.family":"serif","font.serif":["DejaVu Serif"],"axes.grid":True,"grid.alpha":0.3})
W=4.3
F=173.874e6; lam=299792458/F
out={}
def save(fig,n): fig.tight_layout(pad=0.3); fig.savefig(f"/tmp/booklet/fig/{n}.pdf"); plt.close(fig)

g=tworay.ground_constants("wet_ground",F); gm=tworay.ground_constants("medium_dry_ground",F)
out["wet"]=dataclasses.asdict(g); out["med"]=dataclasses.asdict(gm)
psi=np.linspace(0.01,90,900)
fig,ax=plt.subplots(1,2,figsize=(W,1.9))
for pol,ls in (("horizontal","-"),("vertical","--")):
    G=tworay.reflection_coefficient(psi,F,g,pol)
    ax[0].plot(psi,np.abs(G),ls,color="k",label=pol)
    ph=np.degrees(np.angle(G)); ph=np.where(ph>0,ph-360,ph); ax[1].plot(psi,ph,ls,color="k",label=pol)
    i=np.argmin(np.abs(G)); out[f"min_{pol}"]=(float(psi[i]),float(np.abs(G)[i]))
ax[0].set_xlabel("grazing angle (deg)"); ax[0].set_ylabel("|Γ|"); ax[0].set_ylim(0,1.02); ax[0].legend(loc="lower left")
ax[1].set_xlabel("grazing angle (deg)"); ax[1].set_ylabel("phase of Γ (deg)")
save(fig,"fresnel")

# two-ray excess loss over free space vs ground distance, drone 60 m
d=np.linspace(5,1500,3000)
fig,ax=plt.subplots(figsize=(W,2.3))
for ht,pol,ls,c in ((0.05,"horizontal","-","k"),(0.05,"vertical","--","k"),(1.5,"vertical","-","0.6")):
    r=tworay.two_ray(ht,60.0,d,F,g,pol)
    r1=np.hypot(d,60-ht); fs=20*np.log10(4*np.pi*r1/lam)
    ax.plot(d,fs-r.transmission_loss_db,ls,color=c,label=f"tag {ht:g} m, {pol}")
ax.set_xlabel("ground distance (m)"); ax.set_ylabel("gain over free space (dB)"); ax.legend(loc="lower left"); ax.set_ylim(-45,8)
save(fig,"tworay")
for ht,pol in ((0.05,"horizontal"),(0.05,"vertical")):
    for dd in (100,300,1000):
        r=tworay.two_ray(ht,60.0,dd,F,g,pol); r1=np.hypot(dd,60-ht)
        out[f"tr_{ht}_{pol}_{dd}"]=float(20*np.log10(4*np.pi*r1/lam)-r.transmission_loss_db)
for dd in (100,300,1000): out[f"fs_{dd}"]=float(20*np.log10(4*np.pi*np.hypot(dd,60)/lam))

# hanging dipole: gain vs depression angle below horizontal
p=antenna.half_wave_dipole()
dep=np.linspace(0,90,361)
# hanging: +z points down; direction at depression e: theta from +z(down) = 90-e
gdb=p.gain_dbi(90-dep, np.zeros_like(dep))
fig,ax=plt.subplots(figsize=(W,1.9))
ax.plot(dep,np.maximum(gdb,-40),color="k")
ax.set_xlabel("angle of the tag below the drone's horizontal (deg)"); ax.set_ylabel("gain (dBi)"); ax.set_ylim(-40,4)
save(fig,"dipole")
for e in (10,30,45,60,80,85,89): out[f"dip_{e}"]=float(p.gain_dbi(np.array([90-e]),np.array([0.0]))[0])

# blend
dd=np.linspace(0,700,701); w=blend.blend_weight(dd,250,500)
fig,ax=plt.subplots(figsize=(W,1.5)); ax.plot(dd,w,color="k"); ax.set_xlabel("ground distance (m)"); ax.set_ylabel("far-model weight")
save(fig,"blend")

# cover loss vs elevation
from uavrt_sim.models.scenario import TagCoverSpec
fig,ax=plt.subplots(figsize=(W,1.9))
el=np.linspace(1,90,300)
for cs,ls,lab in ((TagCoverSpec(canopy_height_m=15.0,extent_m=None),"-","under 15 m canopy, no edge"),
                  (TagCoverSpec(canopy_height_m=15.0,extent_m=20.0),"--","15 m canopy, edge 20 m away"),
                  (TagCoverSpec(canopy_height_m=1.0,extent_m=2.0),":","a 1 m bush, 2 m across")):
    ax.plot(el,cover.cover_loss_db(cs,F,0.05,el),ls,color="k",label=lab)
ax.set_xlabel("elevation of the drone seen from the tag (deg)"); ax.set_ylabel("cover loss (dB)"); ax.legend(fontsize=6.5)
save(fig,"cover")
out["Am"]=cover.default_max_attenuation_db(F)

# Rician pdfs of envelope power in dB
fig,ax=plt.subplots(figsize=(W,1.9))
rng=np.random.default_rng(1)
for K,ls in ((None,"-"),(3,"--"),(10,":")):
    Kl=0.0 if K is None else 10**(K/10); n=400000
    los=np.sqrt(Kl/(Kl+1)); s=np.sqrt(1/(2*(Kl+1)))
    h=los+s*(rng.standard_normal(n)+1j*rng.standard_normal(n))
    pdb=10*np.log10(np.abs(h)**2)
    hist,edges=np.histogram(pdb,bins=np.linspace(-30,8,200),density=True)
    ax.plot(0.5*(edges[1:]+edges[:-1]),hist,ls,color="k",label=("Rayleigh (no direct path)" if K is None else f"Rician, K = {K} dB"))
    out[f"ric_{K}"]=[float(np.percentile(pdb,q)) for q in (1,10,50)]
ax.set_xlabel("fading gain (dB, mean power 0 dB)"); ax.set_ylabel("probability density"); ax.legend()
save(fig,"rician")

# full model along a line from tag B at Graythwaite
import os; os.environ.setdefault("UAVRT_SIM_DATA","/mnt/user-data/uploads/uavrt_sim_data")
sc=load_scenario("/home/claude/uavrt_sim/scenarios/cumbria-validation.yaml")
tag=[t for t in sc.tags if t.id.endswith("b")][0] if any(t.id.endswith("b") for t in sc.tags) else sc.tags[1]
L=Link(sc); tp=tag.position
gnd=float(L.dem.elevation_amsl_m(tp.lat_deg,tp.lon_deg))
ds=np.concatenate([np.arange(10,100,5),np.arange(100,1500,20)])
rows=[]
for brg in (109.0,):
    for dd in ds:
        e=dd*np.sin(np.radians(brg)); n=dd*np.cos(np.radians(brg))
        lat,lon,_=geometry.enu_to_geodetic(np.array([e]),np.array([n]),np.array([0.0]),GeoPoint(tp.lat_deg,tp.lon_deg,gnd))
        gz=float(L.dem.elevation_amsl_m(float(lat[0]),float(lon[0])))
        r=L.received_power(tag,GeoPoint(float(lat[0]),float(lon[0]),gz+60.0),Attitude(0,0,brg))
        rows.append((dd,r.near_loss_db,r.far_loss_db,r.blended_loss_db,r.received_power_dbm,r.blend_weight,gz))
R=np.array(rows,float)
fig,ax=plt.subplots(figsize=(W,2.3))
ax.plot(R[:,0],-R[:,1],"--",color="0.5",label="near (two-ray)")
ax.plot(R[:,0],-R[:,2],":",color="k",label="far (P.1812)")
ax.plot(R[:,0],R[:,4]-tag.eirp_dbm,"-",color="k",label="blended, all losses")
ax.axvspan(250,500,color="0.9",zorder=0)
ax.set_xscale("log"); ax.set_xlabel("ground distance from tag B (m), drone 60 m above the ground")
ax.set_ylabel("−loss (dB)"); ax.legend(loc="lower left")
save(fig,"line")
out["line"]=[[float(x) for x in R[i]] for i in range(0,len(R),6)]
out["tag"]=tag.id; out["tag_pol"]=tag.polarization; out["tag_h"]=tag.height_agl_m
json.dump(out,open("/tmp/booklet/nums.json","w"),indent=1)
