# yldot family dnbot_d (T14): the owner's up/down-symmetric case, masked (owner, 2026-11-28). Normal form of
# its UETOOLS deck; see family.toml [source] input_changes.
from uedge import *
from h5py import File
from uedge.hdf5 import hdf5_restore

casename = "dnbot_d"
aph.aphdir = "../../data"   # shared rate files, tests/yldot/data (AIUE-91)
api.apidir = "../../data"   # shared rate files, tests/yldot/data (AIUE-91)
com.coronalimpfname = "../../data/mist_c.synthetic"  # for the isimpon=2 variant, Post93 layout, Z=6; not actual data (T169, T17; owner, 2026-11-29, T14)

# ==== SPECIES ====
com.ngsp=1
com.nhsp=2
bbb.isimpon=0

# ==== GRID ====
bbb.mhdgeo=1
com.geometry="dnbot"
com.isnonog=1
bbb.gengrid=0
bbb.GridFileName="gridue.hdf5"
com.isgriduehdf5=1
com.isudsym=1
com.redopltvtag=1  # extrapolate the plate mesh angles: macOS -O3 spread at the outer plate otherwise (AIUE-170's fix; owner, 2026-11-29, T14)
com.nxleg[0,:]=[16, 2]  # nxleg(1,1:2): the deck's row 0 (nxc = nxleg(1,1)+nxcore(1,1) = 30)
com.nxcore[0,:]=[14, 4]  # nxcore(1,1:2)

# ==== SOLVER ====
bbb.svrpkg="nksol"
bbb.premeth="ilut"
bbb.lfililut=200
bbb.lenplufac=300
bbb.lenpfac=200
bbb.rlx=0.1
bbb.epscon1=0.003

# ==== BOUNDARYCONDITIONS ====
bbb.isnicore[0]=1
bbb.ncore[0]=5e+19
bbb.iflcore=1
bbb.pcoree=5000000.0
bbb.pcorei=5000000.0
bbb.istewc=2
bbb.istiwc=2
bbb.isnwcono=2
bbb.isnwconi=1
bbb.nwalli=1e+18
bbb.istepfc=1
bbb.istipfc=1
bbb.isupcore=1
bbb.bcee=4.0
bbb.bcei=2.5
bbb.istgwc=0
bbb.istgpfc=0

# ==== ATOMS ====
bbb.ziin[1]=0
bbb.ineudif=2
bbb.isupgon[0]=1
bbb.isngon[0]=0
bbb.n0g[0]=1e+18
bbb.cngfx=0
bbb.cngfy=0
bbb.cngfloy=0
bbb.ngbackg=10000000000.0
bbb.cngmom=0
bbb.cmwall=0
bbb.cngtgx=0
bbb.cngtgy=0
bbb.cfbgt=0
bbb.kxn=0
bbb.kyn=0
bbb.kxe=1

# ==== PHYSICS ====
bbb.minu[:2]=[2.5, 2.5]
com.istabon=10
bbb.isrecmon=1
bbb.islnlamcon=1
bbb.lnlam=12
bbb.isplflxlv=1
bbb.isplflxlgx=1
bbb.isplflxlgxy=1
bbb.isplflxlvgx=1
bbb.isplflxlvgxy=1
bbb.iswflxlvgy=1
bbb.isplflxltgx=1
bbb.isplflxltgxy=1
bbb.iswflxltgy=1
bbb.isplflxl=1
bbb.cngflox=1
bbb.isupwi=1
bbb.isupwo=1

# ==== CARBON ====
bbb.afracs=0

# ==== DIFFUSIVITIES ====
bbb.isbohmcalc=0
bbb.difutm=0.5
bbb.kyi=0

# ==== FLUXLIM ====
bbb.isflxlde=1
bbb.flalfe=10
bbb.flalfi=10
bbb.flalfv=0.5
bbb.flgamv=1
bbb.flalfgx=1
bbb.flalfgy=1
bbb.flalfgxy=1
bbb.flalftgx=1
bbb.flalftgy=1
bbb.lgmax=0.05
bbb.lgtmax=0.05

# ==== SOURCES ====
bbb.jxsoro[0]=1
bbb.jxsori[0]=1
bbb.matwso[0]=1
bbb.matwsi[0]=1
bbb.wgaso[0]=1000.0
bbb.wgasi[1]=0.2
bbb.nwsor=0
bbb.issorlb[1]=0
bbb.xgasi[1]=0.1
bbb.albdsi[1]=1.0
bbb.igasi[1]=-820.0

# ==== DIFFERENCING ====
bbb.methn=33
bbb.methu=33
bbb.methe=33
bbb.methi=33
bbb.methg=66

# ==== EQUATIONS ====
bbb.isphion=0
bbb.isphiofft=1
bbb.isupon=1
bbb.isnion=1
bbb.isteon=1
bbb.istion=1

# ==== RECYCLING ====
bbb.recycm=-0.95
bbb.recycp[0]=0.99
bbb.recycw[0]=0.99

bbb.allocate()

# ==== SET USER-SPECIFIED DIFFUSIVITIES ====
# inputs.h5: uniform diffusivities, the values of the owner's arrays (T14)
with File("inputs.h5", "r") as f:
    for var, data in f["diffusivities/bbb"].items():
        setattr(bbb, var, data[()])
