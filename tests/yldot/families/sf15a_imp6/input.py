# yldot owner family sf15a_imp6 (tracker T300): sf105_imp6's deck, run as snowflake15, on an INGRID grid (51x12, with adjacent cuts) of a
# synthetic equilibrium (tracker T238, INGRID used once as a generator, owner 2026-11-30, D5; T238's i_gE15_adj).
# Differs from sf105_imp6's deck in com.geometry, the text gridue, com.epslon (T300 task 8) and the
# diffusivities, which sf105_imp6 reads from inputs.h5 and which are constant there (T238 D4).
from uedge import *
from uedge.hdf5 import hdf5_restore

casename = "sf15a_imp6"
aph.aphdir = "../../data"   # shared rate files, tests/yldot/data (AIUE-91)
api.apidir = "../../data"   # shared rate files, tests/yldot/data (AIUE-91)

# ==== SPECIES ====
com.ngsp=2
com.nhsp=2
com.nhgsp=1
bbb.isimpon=6
com.nzsp[0]=6

# ==== GRID ====
bbb.mhdgeo=1
bbb.gengrid=0
com.geometry="snowflake15"
com.isnonog=1
com.redopltvtag=1  # extrapolate the plate mesh angles, as imp7 (AIUE-170): without it the corner ix=1 iy=28 carries the macOS -O3 (FMA) spread that would raise rtol ti 36 % (T21; owner, 2026-11-29, record Q1)
com.epslon=1e-3  # y-guard rows 1e-3 of the next row (default 1e-6): their law-of-cosines vtag reaches angfx at iy = 1, and the steep INGRID corners turned its macOS -O3 (FMA) round-off into rtol rises up to 59x (owner, 2026-11-30, T300 task 8; UEDGE weakness T319)
com.isgriduehdf5=0
bbb.GridFileName="gridue"

# ==== PHYSICS ====
bbb.minu[0]=2
bbb.ziin[0]=1
bbb.znuclin[0]=1
bbb.cngtgx=0
bbb.cngtgy=0

# ==== SOLVER ====
bbb.premeth="ilut"  # as dnull_imp2 and imp7 (owner, 2026-11-29, T21): "banded" over the snowflake cut's wide band took 4.1 GB per child and starved the 16 GB CI runners; yldot and yldot_J bit-identical
bbb.lenplufac=1000
bbb.lfililut=600

# ==== BOUNDARYCONDITIONS ====
bbb.iflcore=1
bbb.pcoree=2000000.0
bbb.pcorei=2000000.0
bbb.isupcore[0]=1
bbb.isnicore[0]=0
bbb.ncore[0]=5e+19
bbb.curcore[0]=0
bbb.isextrnpf=0
bbb.isnwconi[0]=3
bbb.lyni[:2]=[0.05, 0.05]
bbb.nwimin[0]=1e+16
bbb.isextrnw=0
bbb.isnwcono[0]=3
bbb.nwomin[0]=1000000000000000.0
bbb.isextrtpf=0
bbb.isextrtw=0
bbb.istepfc=3
bbb.lyte[:2]=[0.05, 0.05]
bbb.istipfc=3
bbb.lyti[:2]=[0.05, 0.05]
bbb.istewc=3
bbb.istiwc=3
bbb.isupss=1
bbb.isplflxl=1
bbb.isybdryog=1

# ==== ATOMS ====
bbb.ineudif=2
bbb.minu[1]=2
bbb.ziin[1]=0
bbb.znuclin[1]=1
bbb.istgcon[0]=0
bbb.tgas[0]=0
bbb.isnicore[1]=0
bbb.isngcore[0]=0
bbb.albedoc[0]=1
bbb.ngcore[0]=20000000000000.0
bbb.isupcore[1]=1
bbb.istgcore[0]=1
bbb.tgcore[0]=100
bbb.tgwall[0]=0.04
bbb.isnwconi[1]=0
bbb.ifluxni=1
bbb.isnwcono[1]=0
bbb.cfloxiplt=1
bbb.ingb=2
bbb.ngbackg[0]=10000000000.0
bbb.cngfx=1
bbb.cngfy=1
bbb.cngflox[0]=1
bbb.cngfloy[0]=1
bbb.xstscal=0.02
bbb.ngscal=1
bbb.xgscal=0.01
bbb.cngmom=0
bbb.cmwall=0
bbb.cfbgt=0
bbb.kxn=0
bbb.kyn=0

# ==== RATES ====
com.istabon=10
com.isrtndep=1
bbb.icnucx=0
bbb.cnucx=0
bbb.icnuiz=0
bbb.cnuiz=0
bbb.isrecmon=1
bbb.cfrecom=1
bbb.eion=5
bbb.ediss=10

# ==== CARBON ====
com.mcfilename[0]="C_rates.synthetic"  # not actual data (T169)
com.iscxfit=2
bbb.ziin[2:8]=[1, 2, 3, 4, 5, 6]
bbb.minu[2:8]=[12, 12, 12, 12, 12, 12]
bbb.znuclin[2:8]=[6, 6, 6, 6, 6, 6]
bbb.isnicore[2:8]=[1, 1, 1, 1, 1, 1]
bbb.ncore[2:8]=[100000000000.0, 500000000000.0, 1000000000000000.0, 1000000000000000.0, 1000000000000000.0, 1e+17]
bbb.curcore[2:8]=[0, 0, 0, 0, 0, 0]
bbb.isupcore[2:8]=[1, 1, 1, 1, 1, 1]
bbb.isngcore[1]=0
bbb.ngcore[1]=1000000000000000.0
bbb.isnwcono[2:8]=[3, 3, 3, 3, 3, 3]
bbb.nwomin[2:8]=[10000000.0, 10000000.0, 10000000.0, 10000000.0, 10000000.0, 10000000.0]
bbb.isnwconi[2:8]=[3, 3, 3, 3, 3, 3]
bbb.nwimin[2:8]=[10000000.0, 10000000.0, 10000000.0, 10000000.0, 10000000.0, 10000000.0]
bbb.tgwall[1]=0.04
bbb.isbohmms=0
bbb.n0[2:8]=[1e+17, 1e+17, 1e+17, 1e+17, 1e+17, 1e+17]
bbb.n0g[1]=1e+18
bbb.nzbackg=10000000000.0
bbb.inzb=2
bbb.ngbackg[1]=10000000000.0
bbb.ismctab=2
bbb.rcxighg[1]=0
bbb.kelighg[1]=5e-16
bbb.isch_sput[1]=7
bbb.fchemygwi=1
bbb.fchemygwo=1
bbb.fchemylb=1
bbb.fchemyrb=1
bbb.isph_sput[1]=3
bbb.crmb=2
bbb.cizb=1
bbb.fphysylb=1
bbb.fphysyrb=1
bbb.isi_sputw[1]=2
bbb.isi_sputpf[1]=2
bbb.t_wall=300
bbb.t_plat=300

# ==== DIFFUSIVITIES ====
bbb.kxe=1
bbb.kxi=1
bbb.parvis[0]=1
bbb.fcdif=0
bbb.isbohmcalc=0
bbb.inbtdif=0
bbb.inbpdif=0

# ==== FLUXLIM ====
bbb.flalfv=1
bbb.flalfe=0.21
bbb.flalfi=0.21
bbb.flalfgx=1
bbb.flalfgy=1
bbb.flalfgxy=1
bbb.flalftgx=1
bbb.flalftgy=1
bbb.flalfvgx=1e+20
bbb.flalfvgy=1e+20
bbb.flalfvgxy=1e+20
bbb.lgmax=0.1
bbb.lgtmax=0.1
bbb.lgvmax=0.1

# ==== DIFFERENCING ====
bbb.methn=33
bbb.methu=83
bbb.methe=33
bbb.methi=33
bbb.methg=66
bbb.methp=33

# ==== DRIFTS ====
bbb.newbcl=1
bbb.newbcr=1
bbb.b0=20
bbb.rsigpl=1e-08
bbb.cfjhf=1
bbb.cfjve=1
bbb.cfjpy=0
bbb.cfjp2=0
bbb.isfdiax=1
bbb.cfqydbo=1
bbb.cfydd=0
bbb.cf2dd=0
bbb.cftdd=1
bbb.cfyef=1
bbb.cftef=1
bbb.cf2ef=1
bbb.cfybf=1
bbb.cf2bf=1
bbb.cfqybf=1
bbb.cfq2bf=1
bbb.cfqybbo=0
bbb.cfniybbo=0
bbb.cfeeybbo=0
bbb.cfniydbo=1
bbb.cfeeydbo=1
bbb.cfeixdbo=1
bbb.cfeexdbo=1
bbb.isfniycbozero[0]=1
bbb.cfqym=1

# ==== POTENTIAL ====
bbb.isnewpot=1
bbb.rnewpot=1
bbb.iphibcc=3
bbb.isutcore=0
bbb.iphibcwi=0
bbb.iphibcwo=0

# ==== EQUATIONS ====
bbb.isnion[:8]=[1, 1, 1, 1, 1, 1, 1, 1]
bbb.isngon[:3]=[0, 1, 1]
bbb.cnfx=1
bbb.cnfy=1
bbb.cnsor=1
bbb.cnurn=1
bbb.cngsor=1
bbb.cnurg=1
bbb.isupon[:8]=[1, 1, 1, 1, 1, 1, 1, 1]
bbb.isupgon[:3]=[1, 0, 0]
bbb.cmfx=1
bbb.cmfy=1
bbb.cpgx=1
bbb.cnuru=1
bbb.isteon=1
bbb.istion=1
bbb.cfvisx=1
bbb.cfvisy=1
bbb.cvgp=1
bbb.cnure=1
bbb.cnuri=1
bbb.isphion=1
bbb.isphiofft=0

# ==== RECYCLING ====
bbb.bcen=0
bbb.bcenw=0
bbb.recycp[:2]=[1, 1e-10]
bbb.recycw[:2]=[1, 1e-10]
bbb.albedolb[:2]=[[0.99], [1]]
bbb.albedorb[:2]=[[0.99], [1]]
bbb.recycm=-0.5
bbb.nwsor=2
bbb.issorlb[:3]=[1, 1, 1]
bbb.igspsoro[:3]=[1, 1, 2]
bbb.igaso[:3]=[0, 250, 0]
bbb.xgaso[:3]=[0, 2.7, 0]
bbb.wgaso[:3]=[1000.0, 1.2, 1000.0]
bbb.albdso[:3]=[0.99, 1, 0.99]
bbb.matwso[:3]=[1, 1, 1]
bbb.igspsori[:3]=[1, 1, 1]
bbb.igasi[:3]=[0, 0, 0]
bbb.xgasi[:3]=[0, 0, 0]
bbb.wgasi[:3]=[1000.0, 1000.0, 1000.0]
bbb.albdsi[:3]=[0.99, 1, 0.99]
bbb.matwsi[:3]=[1, 1, 1]

# ==== OMP ====
#ppp.OMPParallelJac=1
#ppp.OMPlenpfac=20

bbb.allocate()

# ==== SET USER-SPECIFIED DIFFUSIVITIES ====
# sf105_imp6's inputs.h5 values, all constant, set for this grid's size (tracker T238, owner 2026-11-30, D4)
bbb.isbohmcalc = 0
bbb.fcdif = 1.0
bbb.kye = 0.0
bbb.kyi = 0.2
bbb.difni[:] = 0.0
bbb.difniv[:] = 0.0
bbb.kyev[:] = 0.0
bbb.kyiv[:] = 0.0
bbb.travis[:] = 1.0
bbb.travisv[:] = 0.0
bbb.dif_use[:] = 0.5
bbb.kye_use[:] = 1.0
bbb.kyi_use[:] = 1.0
bbb.tray_use[:] = 2.6
