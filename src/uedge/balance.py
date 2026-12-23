



class UeBalance():
    def __init__(self):
        from numpy import zeros, array
        from uedge import com

        yy = []
        y = list(range(com.ny+2))
        for _ in range(com.nx+2):
            yy.append(y)
        self.yy=array(yy)
        return


    def engbal(self, pwrin=1.0):
        """ Port of bbb.engbal(pwrin) (bbb/oderhs.m): the total energy flow through each cell face, the local
        power-balance error, and the ionization, recombination and radiation totals of the interior cells
        (ix = ixlb+1..ixrb of each mesh region, iy = 1..ny). Attributes are named and shaped as the Fortran's
        Postproc arrays; cells the Fortran does not set stay 0.

        fetx, fety [W]           total energy flow through the x face (ix+1/2) and the y face (iy+1/2) of cell
                                 (ix,iy), for ix = ixlb..ixrb, iy = 0..ny
        engerr [-]               (net inflow - peirad - png2ni - prad vol) / |pwrin| of each interior cell
        pmloss, pmpot, pmrada, pmradm, peirad [W], pmomv [W]    per interior cell
        iion, irecomb, icxgas (ngsp,) [A], iion_tot, irecomb_tot, icxgas_tot [A]
        pradrc, pradiz, pradht, prdiss, pibirth, pbinde, pbindrc, pradzbind, pradfft, pvmomcx [W]
        pradimp (nzspmx+1, ngsp-1), pradimpt (ngsp,) [W]

        With bbb.ishosor = 1 it first overwrites bbb.prad and bbb.pradz with their volume averages, as the
        Fortran does. Known defects of the Fortran are kept (a like-for-like port).
        """
        from uedge import bbb, com, aph
        from numpy import zeros, cos, arange, where

        nx, ny, nxpt = com.nx, com.ny, com.nxpt
        ixm1, ixp1 = bbb.ixm1, bbb.ixp1
        mi, upi, up = bbb.mi, bbb.upi, bbb.up
        ev = bbb.ev

        if bbb.ishosor == 1:
            # Volume-average prad and each impurity charge state's pradz in place, as the Fortran does
            self._volavenv(bbb.prad, bbb.psor_tmpov)
            for jz in range(com.ngsp - com.nhgsp):
                for iimp in range(com.nzsp[jz] + 1):
                    self._volavenv(bbb.pradz[:, :, iimp, jz], bbb.psor_tmpov)

        # Total energy flow through the faces of each mesh region: thermal plus parallel kinetic energy and
        # viscous flow of the nusp momentum species, minus the work of the cross-field momentum flow fmixy
        self.fetx = zeros((nx+2, ny+2))
        self.fety = zeros((nx+2, ny+2))
        for jx in range(nxpt):
            ix = arange(com.ixlb[jx], com.ixrb[jx]+1)[:, None]
            iy = arange(0, ny+1)[None, :]
            ix1 = ixm1[ix, iy]
            ix2 = ixp1[ix, iy]
            thetaix = 0.5*(com.angfx[ix1, iy] + com.angfx[ix, iy])
            thetaix2 = 0.5*(com.angfx[ix, iy] + com.angfx[ix2, iy])
            fetx = zeros(ix1.shape)
            fety = zeros(ix1.shape)
            for id in range(com.nusp):
                u = upi[:, :, id]
                if (bbb.isupgon[0] == 1) and (bbb.zi[id] == 0):
                    # inertial atoms: visy is a corner value, so the face (ix,iy+1/2) takes the mean of its two
                    # corners (T449)
                    eta_dup2dy = 0.25*0.5*(bbb.visy[ix, iy, id] + bbb.visy[ix1, iy, id])*(
                        (u[ix1, iy+1] + u[ix, iy+1])**2 - (u[ix1, iy] + u[ix, iy])**2)
                else:
                    eta_dup2dy = 0.25*(bbb.visy[ix, iy+1, id]*(u[ix1, iy+1] + u[ix, iy+1])**2
                                       - bbb.visy[ix, iy, id]*(u[ix1, iy] + u[ix, iy])**2)
                fety = fety + (mi[id]/32)*(u[ix1, iy] + u[ix, iy] + u[ix1, iy+1] + u[ix, iy+1])**2 \
                    * bbb.fniy[ix, iy, id] - bbb.cfvisy*0.5*com.sy[ix, iy]*com.gyf[ix, iy]*eta_dup2dy
                fetx = fetx + 0.5*mi[id]*u[ix, iy]**2*bbb.fnix[ix, iy, id] - bbb.cfvisx*0.25*com.sx[ix, iy]*(
                    bbb.visx[ix, iy, id]*com.gx[ix, iy]*cos(thetaix)*(u[ix, iy]**2 - u[ix1, iy]**2)
                    + bbb.visx[ix2, iy, id]*com.gx[ix2, iy]*cos(thetaix2)*(u[ix2, iy]**2 - u[ix, iy]**2))
                fetx = fetx - u[ix, iy]*bbb.fmixy[ix, iy, id]
            self.fety[ix, iy] = fety + bbb.feey[ix, iy] + bbb.feiy[ix, iy]
            self.fetx[ix, iy] = fetx + bbb.feex[ix, iy] + bbb.feix[ix, iy]

        # A plate face takes the one-sided viscous flux when ckinfl != 1, not on a closed core row (T440)
        if abs(bbb.ckinfl - 1.) > 1.e-10:
            iy = arange(0, ny+1)
            for jx in range(nxpt):
                ixt, ixr = com.ixlb[jx], com.ixrb[jx]
                ixt1, ixr1 = ixt + 1, ixr - 1
                plate = ~self._closed_face(ixr, iy)
                fetx_t = zeros(iy.shape)
                fetx_r = zeros(iy.shape)
                for id in range(com.nfsp):
                    fetx_t = fetx_t + 0.5*mi[id]*up[ixt, iy, id]**2*bbb.fnix[ixt, iy, id] \
                        - bbb.ckinfl*0.5*com.sx[ixt, iy]*bbb.visx[ixt1, iy, id]*com.gx[ixt1, iy] \
                        * (up[ixt1, iy, id]**2 - up[ixt, iy, id]**2)
                    fetx_r = fetx_r + 0.5*mi[id]*up[ixr, iy, id]**2*bbb.fnix[ixr, iy, id] \
                        - bbb.ckinfl*0.5*com.sx[ixr, iy]*bbb.visx[ixr, iy, id]*com.gx[ixr, iy] \
                        * (up[ixr, iy, id]**2 - up[ixr1, iy, id]**2)
                fetx_t = fetx_t + bbb.feex[ixt, iy] + bbb.feix[ixt, iy]
                fetx_r = fetx_r + bbb.feex[ixr, iy] + bbb.feix[ixr, iy]
                self.fetx[ixt, iy] = where(plate, fetx_t, self.fetx[ixt, iy])
                self.fetx[ixr, iy] = where(plate, fetx_r, self.fetx[ixr, iy])

        # Interior cells (ix = ixlb+1..ixrb, iy = 1..ny): the Fortran sets the per-cell arrays and sums only there
        cell = zeros((nx+2, ny+2), bool)
        for jx in range(nxpt):
            cell[com.ixlb[jx]+1:com.ixrb[jx]+1, 1:ny+1] = True
        ix, iy = cell.nonzero()
        ix1 = ixm1[ix, iy]
        ix2 = ixp1[ix, iy]
        vol = com.vol[ix, iy]

        def interior(a):
            """ a per-cell array of the interior cells, 0 elsewhere """
            out = zeros((nx+2, ny+2))
            out[ix, iy] = a
            return out

        # peirad: electron and ion energy lost to radiation, ionization and dissociation; the binding energy is
        # in eeli but carried by the ions
        psordis2 = bbb.psordis[ix, iy, 1]
        self.pmloss = interior((1-bbb.ismolcrm)*bbb.cnsor*(bbb.ediss*ev*(0.5*psordis2)
                                                         + bbb.ceisor*bbb.eion*ev*psordis2)
                               + bbb.ismolcrm*bbb.cnsor*(bbb.cmesori*(bbb.emolia[ix, iy, 0] + bbb.emolia[ix, iy, 1])
                                                         + bbb.cmesore*bbb.edisse[ix, iy]))
        self.pmpot = zeros((nx+2, ny+2))
        self.pmrada = zeros((nx+2, ny+2))
        self.pmradm = zeros((nx+2, ny+2))
        if bbb.ishymol == 1:    # ng(,,2) is H2 only when ishymol = 1 (AIUE-151)
            for pm, rate in ((self.pmpot, 22), (self.pmrada, 23), (self.pmradm, 24)):
                for i, j in zip(ix, iy):
                    pm[i, j] = bbb.ismolcrm*bbb.ng[i, j, 1]*com.vol[i, j] \
                        * aph.sv_crumpet(bbb.te[i, j], bbb.ne[i, j], rate)
        self.peirad = interior(bbb.cnsor*(bbb.erliz[ix, iy] + bbb.erlrc[ix, iy] + bbb.ebind*ev*bbb.psor[ix, iy, 0]
                                          - bbb.ebind*ev*bbb.psorrg[ix, iy, 0] + self.pmloss[ix, iy]))

        # pmomv: power exchanged between ions and atoms by the parallel flow (0 for inertial atoms)
        self.pmomv = zeros((nx+2, ny+2))
        if bbb.isupgon[0] == 0:
            ngtg = bbb.ng[:, :, 0]*bbb.tg[:, :, 0]
            self.pmomv = interior(
                bbb.cngmom[0]*up[ix, iy, 0]*com.sx[ix, iy]*com.rrv[ix, iy]*(ngtg[ix2, iy] - ngtg[ix, iy])
                + bbb.cmwall[0]*0.125*mi[0]*(up[ix, iy, 0] + up[ix1, iy, 0])**2*bbb.ng[ix, iy, 0]
                * bbb.nucx[ix, iy, 0]*vol)
        self.pvmomcx = self.pmomv[ix, iy].sum()

        engerr = (self.fetx[ix1, iy] - self.fetx[ix, iy] + self.fety[ix, iy-1] - self.fety[ix, iy]
                  - self.peirad[ix, iy] - bbb.png2ni[ix, iy])/abs(pwrin)
        if bbb.isimpon != 0:
            engerr = engerr - bbb.prad[ix, iy]*vol/abs(pwrin)
        self.engerr = interior(engerr)

        # Ionization, recombination and charge-exchange currents per gas species (not the molecules)
        self.iion = zeros(com.ngsp)
        self.irecomb = zeros(com.ngsp)
        self.icxgas = zeros(com.ngsp)
        for igsp in range(com.ngsp):
            if (bbb.ishymol == 0) or (igsp != 1):
                self.iion[igsp] = -(bbb.cnsor*bbb.qe*bbb.psorg[ix, iy, igsp]).sum()
                self.irecomb[igsp] = -(bbb.cnsor*bbb.qe*bbb.psorrg[ix, iy, igsp]).sum()
                self.icxgas[igsp] = -(bbb.qe*bbb.psorcxg[ix, iy, igsp]).sum()
        self.iion_tot = self.iion.sum()
        self.irecomb_tot = self.irecomb.sum()
        self.icxgas_tot = self.icxgas.sum()

        # Hydrogen radiation, binding energy, dissociation and Franck-Condon totals
        cold = bbb.ccoldsor*bbb.ng[ix, iy, 0]*(1.5*bbb.ti[ix, iy] - bbb.eion*ev)*bbb.nucx[ix, iy, 0]*vol
        self.pradrc = (bbb.cnsor*bbb.erlrc[ix, iy]).sum()
        self.pradiz = ((bbb.eeli[ix, iy] - bbb.ebind*ev)*bbb.psor[ix, iy, 0]).sum()
        self.pbinde = (bbb.ebind*ev*bbb.psor[ix, iy, 0]).sum()
        self.pbindrc = (bbb.ebind*ev*bbb.psorrg[ix, iy, 0]).sum()
        self.prdiss = ((1-bbb.ismolcrm)*(bbb.ediss*ev*(0.5*psordis2))
                       + bbb.ismolcrm*bbb.cmesore*bbb.edisse[ix, iy]).sum()
        self.pibirth = ((1-bbb.ismolcrm)*(bbb.ceisor*bbb.eion*ev*psordis2 - cold)
                        + bbb.ismolcrm*(bbb.ceisor*bbb.cmesore*(bbb.emolia[ix, iy, 0] + bbb.emolia[ix, iy, 1])
                                        - cold)).sum()
        self.pradht = self.pradiz + self.pradrc

        # Impurity radiation: fixed fraction (isimpon 2, 7) or per charge state (isimpon > 2)
        self.pradfft = 0.
        if bbb.isimpon in (2, 7):
            self.pradfft = (bbb.pradcff[ix, iy]*vol).sum()
        self.pradimp = zeros((com.nzspmx+1, com.ngsp-1))
        self.pradimpt = zeros(com.ngsp)
        self.pradzbind = 0.
        if bbb.isimpon > 2:
            for jz in range(com.ngsp - com.nhgsp):
                for iimp in range(com.nzsp[jz] + 1):
                    self.pradimp[iimp, jz] = (bbb.pradz[ix, iy, iimp, jz]*vol).sum()
                self.pradimpt[jz] = self.pradimp[:com.nzsp[jz]+1, jz].sum()
            self.pradzbind = ((bbb.pwrze[ix, iy] - bbb.prad[ix, iy])*vol).sum()


    def calc_engerr(self, pwrin=1, redo=True):
        """ engerr is set by engbal(pwrin); kept for scripts that call calc_engerr. """
        self.engbal(pwrin)


    @staticmethod
    def _closed_face(ix, iy):
        """ closed_face of bbb/geometry.m for face ix and the rows iy (an array): True where face ix is the
        closing face of a closed core row of a limiter geometry (T413, T440), so not a plate. """
        from uedge import bbb, com
        from numpy import asarray, zeros

        iy = asarray(iy)
        closed = zeros(iy.shape, bool)
        if (bbb.mhdgeoe < 0) or (com.nxpt != 1):
            return closed
        if (bbb.ixmnbcl != 1) or (bbb.ixmxbcl != 1):
            return closed
        if com.iysptrx >= com.ny:
            return closed
        if (bbb.isfixlb[0] != 0) or (bbb.isfixrb[0] != 0):
            return closed
        if ix != com.ixrb[0]:
            return closed
        rows = (iy >= 0) & (iy <= com.ny+1)
        closed[rows] = bbb.ixp1[ix, iy[rows]] == com.ixlb[0] + 1
        return closed


    @staticmethod
    def _volavenv(ps, work):
        """ volavenv of bbb/oderhs.m on ix = 1..nx, iy = 1..ny, in place: a cell's value becomes the geometric
        mean of itself (weight 1-4 fsprd) and its four neighbours (fsprd each), where none of the five is 0.
        work is the Fortran's work array (bbb.psor_tmpov). The loops are the Fortran's: the second one reads
        neighbours it has already updated. """
        from uedge import bbb, com
        from math import log, exp, copysign

        fsprd = float(bbb.fsprd)
        fs0 = 1. - 4*fsprd
        ny = com.ny

        def neighbours(ix, iy):
            return int(bbb.ixm1[ix, iy]), int(bbb.ixp1[ix, iy]), max(0, iy-1), min(ny+1, iy+1)

        def nonzero(ix, iy, ix1, ix2, iy1, iy2):
            return abs(ps[ix, iy]*ps[ix1, iy]*ps[ix2, iy]*ps[ix, iy1]*ps[ix, iy2]) > 1.e-200

        for iy in range(1, ny+1):
            for ix in range(1, com.nx+1):
                ix1, ix2, iy1, iy2 = neighbours(ix, iy)
                if nonzero(ix, iy, ix1, ix2, iy1, iy2):
                    work[ix, iy] = fs0*log(abs(ps[ix, iy])) + fsprd*log(abs(ps[ix1, iy])) \
                        + fsprd*log(abs(ps[ix2, iy])) + fsprd*log(abs(ps[ix, iy1])) \
                        + fsprd*log(abs(ps[ix, iy2]))
        for iy in range(1, ny+1):
            for ix in range(1, com.nx+1):
                ix1, ix2, iy1, iy2 = neighbours(ix, iy)
                if nonzero(ix, iy, ix1, ix2, iy1, iy2):
                    ps[ix, iy] = copysign(exp(work[ix, iy]), -1. if ps[ix, iy] < 0. else 1.)


    def pradpltwl(self):
        """ Port of bbb.pradpltwl (bbb/oderhs.m): the radiation power flux on the divertor plates, the outer
        wall and the private-flux walls. Each cell ix = 1..nx, iy = 1..ny radiates its hydrogen (h) and impurity
        (z) power isotropically in the R-Z plane; a surface element gets the fraction of 2 pi that it subtends
        at the cell centre, divided by its area.

        pwr_plth, pwr_pltz (ny+2, 2*nxpt) [W/m^2]     plate ip: face ixlb (ip even) or ixrb+1 (ip odd) of
                                                       mesh region ip//2
        pwr_wallh, pwr_wallz (nx+2,) [W/m^2]          outer wall, iy = ny+1
        pwr_pfwallh, pwr_pfwallz (nx+2, nxpt) [W/m^2]  private-flux wall, iy = 0; per X-point ip only its
                                                       core faces ixpt1 < ix <= ixpt2 are set to 0
        """
        from uedge import bbb, com
        from numpy import zeros, arctan2, minimum

        nx, ny, nxpt, nj = com.nx, com.ny, com.nxpt, com.nxomit
        pi = bbb.pi

        # Sources: cell centres (corner 0 of rm, zm), hydrogen and impurity power of each cell
        rs = com.rm[1+nj:nx+1+nj, 1:ny+1, 0]
        zs = com.zm[1+nj:nx+1+nj, 1:ny+1, 0]
        hydrogen = ((bbb.eeli - bbb.ebind*bbb.ev)*bbb.psor[:, :, 0] + bbb.erlrc)[1:nx+1, 1:ny+1]
        if bbb.isimpon > 0:
            impurity = bbb.prad[1:nx+1, 1:ny+1]*com.vol[1:nx+1, 1:ny+1]
        else:
            impurity = zeros((nx, ny))

        def fraction(r1, z1, r2, z2):
            """ (viewing element, ix, iy): the fraction of 2 pi that each element, from corner (r1,z1) to
            corner (r2,z2), subtends at each source cell """
            theta_ray1 = arctan2(z1[:, None, None] - zs, r1[:, None, None] - rs)
            theta_ray2 = arctan2(z2[:, None, None] - zs, r2[:, None, None] - rs)
            dtheta = abs(theta_ray1 - theta_ray2)
            return minimum(dtheta, 2*pi - dtheta)/(2*pi)

        def flux(frth, area):
            """ (h, z) power flux on each viewing element of the given areas """
            return ((hydrogen*frth)/area[:, None, None]).sum(axis=(1, 2)), \
                ((impurity*frth)/area[:, None, None]).sum(axis=(1, 2))

        # Divertor plates, viewing elements iy = 1..ny between corners 1 and 3 of the plate face
        self.pwr_plth = zeros((ny+2, 2*nxpt))
        self.pwr_pltz = zeros((ny+2, 2*nxpt))
        iyv = slice(1, ny+1)
        for ip in range(2*nxpt):
            ixv = com.ixlb[ip//2] if (ip % 2 == 0) else com.ixrb[ip//2] + 1
            frth = fraction(com.rm[ixv+nj, iyv, 1], com.zm[ixv+nj, iyv, 1],
                            com.rm[ixv+nj, iyv, 3], com.zm[ixv+nj, iyv, 3])
            sxo = com.sx[ixv, iyv]/com.cosangfx[ixv, iyv]
            self.pwr_plth[iyv, ip], self.pwr_pltz[iyv, ip] = flux(frth, sxo)
        for pwr in (self.pwr_plth, self.pwr_pltz):
            pwr[0] = pwr[1]
            pwr[ny+1] = pwr[ny]

        # Outer wall (iy = ny+1) and private-flux wall (iy = 0), elements ix = 1..nx between corners 1 and 2
        ixv = slice(1+nj, nx+1+nj)
        self.pwr_wallh = zeros(nx+2)
        self.pwr_wallz = zeros(nx+2)
        frth = fraction(com.rm[ixv, ny+1, 1], com.zm[ixv, ny+1, 1], com.rm[ixv, ny+1, 2], com.zm[ixv, ny+1, 2])
        self.pwr_wallh[1:nx+1], self.pwr_wallz[1:nx+1] = flux(frth, com.sy[1:nx+1, ny+1])
        for pwr in (self.pwr_wallh, self.pwr_wallz):    # prad(0,) is not calculated
            pwr[0] = pwr[1]
            pwr[nx+1] = pwr[nx]

        self.pwr_pfwallh = zeros((nx+2, nxpt))
        self.pwr_pfwallz = zeros((nx+2, nxpt))
        frth = fraction(com.rm[ixv, 0, 1], com.zm[ixv, 0, 1], com.rm[ixv, 0, 2], com.zm[ixv, 0, 2])
        pfh, pfz = flux(frth, com.sy[1:nx+1, 0])
        for ip in range(nxpt):
            self.pwr_pfwallh[1:nx+1, ip] = pfh
            self.pwr_pfwallz[1:nx+1, ip] = pfz
            core = slice(max(com.ixpt1[ip]+1, 1), min(com.ixpt2[ip], nx)+1)    # 0 in the core region
            self.pwr_pfwallh[core, ip] = 0.
            self.pwr_pfwallz[core, ip] = 0.
            for pwr in (self.pwr_pfwallh, self.pwr_pfwallz):
                pwr[0, ip] = pwr[1, ip]
                pwr[nx+1, ip] = pwr[nx, ip]


    def plateflux(self):
        """ Port of bbb.plateflux (bbb/oderhs.m): particle and power fluxes to the divertor plates of each mesh
        region jx (left plate: face ixlb, right plate: face ixrb), set on the plate elements iy = 1..ny+1 and then
        the Fortran's corner copies; a closed core row (T440) has no plate and gets 0. Calls pradpltwl.

        gdilb, gdirb (ny+2, nisp, nxpt) [1/m^2 s]  ion particle flux onto the plate, species 0..nfsp-1
        engilb, engirb (ny+2, nisp, nxpt) [V]       mean ion energy 2 ti/ev + zi (phi - phi0)
        sdilb, sdirb (ny+2, nxpt) [W/m^2]           ion power flux: parallel kinetic, viscous, feix
        sdelb, sderb (ny+2, nxpt) [W/m^2]           electron power flux: feex + fqx (phi - phi0)
        sbindlb, sbindrb (ny+2, nxpt) [W/m^2]       binding energy flux of the hydrogen ions
        sdrlb, sdrrb (ny+2, nxpt) [W/m^2]           radiation power flux, pwr_plth + pwr_pltz
        sdtlb, sdtrb (ny+2, nxpt) [W/m^2]           sde + sdi + sbind (without the radiation)

        Also kept, which the Fortran computes but throws away (locals there): per species sdilbd, sdirbd
        (ny+2, nfsp, nxpt); the approximate atom power flux sdnlb, sdnrb (ny+2, nxpt), set when isupgon(1) = 1;
        and the plate totals pdivilb, pdivirb, pdivelb, pdiverb, pbindlb, pbindrb, pdivnlb, pdivnrb (nxpt,) [W]
        over the elements iy = 1..ny+1. sdnlb/sdnrb take the atoms' sdilbd/sdirbd(iy, species 2, jx), where the
        Fortran reads sdilbd/sdirbd(iy, jx, 2) (indices swapped; out of bounds for nxpt = 1), and pdivnlb/pdivnrb
        start from 0 (not initialised in the Fortran).
        """
        from uedge import bbb, com
        from numpy import zeros, arange

        ny, nxpt, nfsp = com.ny, com.nxpt, com.nfsp
        ev, mi, zi = bbb.ev, bbb.mi, bbb.zi
        fnix, up, upi = bbb.fnix, bbb.up, bbb.upi

        # Particle flux and mean ion energy
        for var in ['gdilb', 'gdirb', 'engilb', 'engirb']:
            self.__dict__[var] = zeros((ny+2, com.nisp, nxpt))
        for jx in range(nxpt):
            ixi, ixo = com.ixlb[jx], com.ixrb[jx]
            iy = arange(1, ny+2)
            iy = iy[~self._closed_face(ixo, iy)]       # a closed core row has no plate: 0
            sxo = com.sx[ixo, iy]/com.cosangfx[ixo, iy]
            sxi = com.sx[ixi, iy]/com.cosangfx[ixi, iy]
            for id in range(nfsp):
                self.gdilb[iy, id, jx] = -fnix[ixi, iy, id]/sxi
                self.gdirb[iy, id, jx] = fnix[ixo, iy, id]/sxo
                self.engilb[iy, id, jx] = 2.*bbb.ti[ixi, iy]/ev + zi[id]*(bbb.phi[ixi, iy] - bbb.phi0l[iy, jx])
                self.engirb[iy, id, jx] = 2.*bbb.ti[ixo+1, iy]/ev + zi[id]*(bbb.phi[ixo+1, iy] - bbb.phi0r[iy, jx])
        for var in ['gdilb', 'gdirb', 'engilb', 'engirb']:
            self.__dict__[var][0] = self.__dict__[var][1]
            self.__dict__[var][ny+1] = self.__dict__[var][ny]

        # Radiation power flux: plates 2 jx//2 ... (left) and the next one (right), as the Fortran's iu
        self.pradpltwl()
        self.sdrlb = zeros((ny+2, nxpt))
        self.sdrrb = zeros((ny+2, nxpt))
        for jx in range(nxpt):
            iu = 2*((jx+1)//2)
            plate = ~self._closed_face(com.ixrb[jx], arange(0, ny+2))
            self.sdrlb[:, jx] = (self.pwr_plth[:, iu] + self.pwr_pltz[:, iu])*plate
            self.sdrrb[:, jx] = (self.pwr_plth[:, iu+1] + self.pwr_pltz[:, iu+1])*plate

        # Ion, electron and binding power fluxes, and the plate totals
        for var in ['sdilb', 'sdirb', 'sdelb', 'sderb', 'sbindlb', 'sbindrb', 'sdtlb', 'sdtrb', 'sdnlb', 'sdnrb']:
            self.__dict__[var] = zeros((ny+2, nxpt))
        self.sdilbd = zeros((ny+2, nfsp, nxpt))
        self.sdirbd = zeros((ny+2, nfsp, nxpt))
        for var in ['pdivilb', 'pdivirb', 'pdivelb', 'pdiverb', 'pbindlb', 'pbindrb', 'pdivnlb', 'pdivnrb']:
            self.__dict__[var] = zeros(nxpt)
        for jx in range(nxpt):
            ixi, ixo = com.ixlb[jx], com.ixrb[jx]
            iy = arange(1, ny+2)
            iy = iy[~self._closed_face(ixo, iy)]       # a closed core row has no plate: 0
            sxo = com.sx[ixo, iy]/com.cosangfx[ixo, iy]
            sxi = com.sx[ixi, iy]/com.cosangfx[ixi, iy]
            sdirb = zeros(iy.shape)
            sdilb = zeros(iy.shape)
            for id in range(nfsp):
                u = upi if zi[id] > 0 else up       # upi = 0 for neutral species; up instead
                self.sdirbd[iy, id, jx] = (0.5*mi[id]*u[ixo, iy, id]**2*fnix[ixo, iy, id])/sxo
                self.sdilbd[iy, id, jx] = (-0.5*mi[id]*u[ixi, iy, id]**2*fnix[ixi, iy, id])/sxi
                sdirb = sdirb + self.sdirbd[iy, id, jx]
                sdilb = sdilb + self.sdilbd[iy, id, jx]
            for id in range(com.nusp):              # viscous power; up of a neutral species is not 0
                tempvo = -bbb.ckinfl*0.5*com.sx[ixo, iy]*bbb.visx[ixo, iy, id]*com.gx[ixo, iy] \
                    * (up[ixo, iy, id]**2 - up[ixo-1, iy, id]**2)/sxo
                tempvi = bbb.ckinfl*0.5*com.sx[ixi, iy]*bbb.visx[ixi+1, iy, id]*com.gx[ixi+1, iy] \
                    * (up[ixi+1, iy, id]**2 - up[ixi, iy, id]**2)/sxi
                self.sdirbd[iy, id, jx] += tempvo
                sdirb = sdirb + tempvo
                self.sdilbd[iy, id, jx] += tempvi
                sdilb = sdilb + tempvi
            self.sdirb[iy, jx] = sdirb + bbb.feix[ixo, iy]/sxo
            self.sbindrb[iy, jx] = fnix[ixo, iy, 0]*bbb.ebind*ev/sxo
            self.sderb[iy, jx] = (bbb.feex[ixo, iy] + bbb.fqx[ixo, iy]*(bbb.phi[ixo+1, iy] - bbb.phi0r[iy, jx]))/sxo
            self.sdtrb[iy, jx] = self.sderb[iy, jx] + self.sdirb[iy, jx] + self.sbindrb[iy, jx]
            self.sdilb[iy, jx] = sdilb - bbb.feix[ixi, iy]/sxi
            self.sbindlb[iy, jx] = -fnix[ixi, iy, 0]*bbb.ebind*ev/sxi
            self.sdelb[iy, jx] = -(bbb.feex[ixi, iy] + bbb.fqx[ixi, iy]*(bbb.phi[ixi, iy] - bbb.phi0l[iy, jx]))/sxi
            self.sdtlb[iy, jx] = self.sdelb[iy, jx] + self.sdilb[iy, jx] + self.sbindlb[iy, jx]
            self.pdivirb[jx] = (self.sdirb[iy, jx]*sxo).sum()
            self.pdiverb[jx] = (self.sderb[iy, jx]*sxo).sum()
            self.pdivilb[jx] = (self.sdilb[iy, jx]*sxi).sum()
            self.pdivelb[jx] = (self.sdelb[iy, jx]*sxi).sum()
            self.pbindrb[jx] = (self.sbindrb[iy, jx]*sxo).sum()
            self.pbindlb[jx] = (self.sbindlb[iy, jx]*sxi).sum()
            if bbb.isupgon[0] == 1:                 # approximate atom power flux
                ti = bbb.ti
                self.sdnrb[iy, jx] = self.sdirbd[iy, 1, jx] + (
                    com.sx[ixo, iy]*bbb.hcxn[ixo, iy]*com.gxf[ixo, iy]*(ti[ixo, iy] - ti[ixo+1, iy])
                    + 2.5*fnix[ixo, iy, 1]*ti[ixo+1, iy])/sxo
                self.sdnlb[iy, jx] = self.sdilbd[iy, 1, jx] - (
                    com.sx[ixi, iy]*bbb.hcxn[ixi, iy]*com.gxf[ixi, iy]*(ti[ixi, iy] - ti[ixi+1, iy])
                    + 2.5*fnix[ixi, iy, 1]*ti[ixi, iy])/sxi
                self.pdivnrb[jx] = (self.sdnrb[iy, jx]*sxo).sum()
                self.pdivnlb[jx] = (self.sdnlb[iy, jx]*sxi).sum()

        # Corner values, as the Fortran (sbind* and the iy = 0 element of sdr* are not copied there)
        for var in ['sdtlb', 'sdelb', 'sdilb', 'sdtrb', 'sderb', 'sdirb']:
            self.__dict__[var][0] = self.__dict__[var][1]
            self.__dict__[var][ny+1] = self.__dict__[var][ny]
        for var in ['sdrlb', 'sdrrb']:
            self.__dict__[var][ny+1] = self.__dict__[var][ny]


    def platedist(self):
        from numpy import sum, cos, zeros, cumsum, concatenate
        from uedge import com

        self.ydpin, self.ydpout = zeros((com.ny+2,)), zeros((com.ny+2,))
        
        self.ydpin = concatenate(([0],cumsum( ( 1/com.gy[0,:com.ny+1] + 1/com.gy[0,1:com.ny+2]) / \
                    ( cos(com.angfx[0,:com.ny+1])+cos(com.angfx[0,1:com.ny+2]) )))) \
                - sum( 1/(com.gy[0,:com.iysptrx+1]*cos(com.angfx[0,:com.iysptrx+1])))
        self.ydpout = concatenate(([0],cumsum( ( 1/com.gy[com.nx,:com.ny+1] + 1/com.gy[com.nx,1:com.ny+2]) / \
                    ( cos(com.angfx[com.nx,:com.ny+1])+cos(com.angfx[com.nx,1:com.ny+2]) )))) \
                    - sum( 1/(com.gy[com.nx,:com.iysptrx+1]*cos(com.angfx[com.nx,:com.iysptrx+1])))


        return

    def balance_power(self, redo=True):
        # converted into UeBalance by AH on March 25, 2025
        # balancee as of 22Dec21, now includes molecular energy fluxes to plate/walls
        # sdmin, sdmout, pwallm, and ppfm, as well as impurity ion binding energy
        # heating on plates (sbindzin, sbindzout) (GDP 11 June 2018).
        # As before, also ncludes neutral energy fluxes to plates and walls.
        #
        # added sbindzin, sbindzout, pbindzin, pbindzout	11 June 2018 (GDP)
        # TOTAL POWER AND PARTICLE FLOWS
        from uedge import bbb, com
        from numpy import cos, zeros, sqrt, pi, sum

        def have(x1, x2):
           # The function ave gives the harmonic average of two numbers
           return (2*x1*x2)/(x1+x2)


        if redo:
            self.engbal()
            self.pradpltwl()
        """ INITIALIZE VARIABLES """
        for var in [
            'pradhpf', 'pradzpf', 
            'pdiviin', 'pdiviout', 'pdivein', 'pdiveout', 'pdivmin', 'pdivmout',
            'pbindout', 'pbindin', 'pdivnout', 'pdivnin', 'pbindzout', 
            'pbindzin', 'pneutout', 'pneutin', 'pradhout', 'pradhin',
            'pradzin', 'pradzout', 'pwalli', 'psepi', 'psepe', 'psepbd',
            'pbcorei', 'pbcoree', 'pbcorebd'
        ]:
            self.__dict__[var] = 0

        for var in ['sneutpf', 'sneutw', 'ppfi', 'ppfe', 'pwalle', 'pwallm',
            'ppfm', 'pwallbd', 'ppfbd', 'pneutpf'
            'pwalli', 'pwalle', 'pwallm', 'pwallbd', 'pradhwall', 'pradzwall',
            'pneutw', 'pwalli', 'ppfi', 'ppfe', 'ppfm', 'ppfbd', 'pneutpf'
        ]:
            self.__dict__[var] = zeros((com.nx+2,))

        for var in [
            'sdrout', 'sdrin', 'sdeout', 'sdmout',
            'sdmin', 'sdein', 'sdtout', 'sdtin', 'sbindout', 'sbindin',
            'sbindzout', 'sbindzin', 'sneutout', 'sneutin',
            'sdnout', 'sdnin'
        ]:
            self.__dict__[var] = zeros((com.ny+2,))

        for var in ['sdiout', 'sdiin']:
            self.__dict__[var] = zeros((com.ny+2,com.nfsp))

          
        # note: ixi=ixdivin has been set to 1 to allow velocity derivatives to be calc.

        iycore = int(bbb.isguardc == 0)
        # Determine if molecular hydrogen energy fluxes are present
        if(com.ngsp >= 2) and (bbb.ishymol*bbb.istgon[1] == 1):
           ishymoleng = 1
        else: 
           ishymoleng = 0

        # power outflow from separatrix
        try:
           fluxfacy = bbb.fluxfacy
        except:
           fluxfacy=1.
        try:
           cenggpl = bbb.cenggpl
        except:
           cenggpl = 0
        try:
           cenggw = bbb.cenggw
        except:
           cenggw = 0

        """ POWER ACROSS SEPARATRIX """
        iy = com.iysptrx
        self.psepi += fluxfacy*(
            bbb.feiy[:,iy] + (bbb.mi[0]/32)*(\
                (bbb.up[bbb.ixm1, self.yy] + bbb.up)[:,iy,0] \
                + (bbb.up[bbb.ixm1, self.yy] + bbb.up)[:,iy+1,0] \
            )**2*bbb.fniy[:,iy,0] - bbb.cfvisy*0.125*com.sy[:,iy] \
            * have( 
                (bbb.visy[:,:,0]*com.gy)[:,iy], 
                (bbb.visy[:,:,0]*com.gy)[:,iy+1]
            ) * ( \
                (bbb.up[bbb.ixm1,self.yy]+bbb.up)[:,iy+1,0]**2 \
                - (bbb.up[bbb.ixm1, self.yy]+bbb.up)[:,iy,0]**2
        ))
        self.psepe += fluxfacy*bbb.feey[:,iy]
        self.psepbd += fluxfacy*bbb.fniy[:,iy,0]*bbb.ebind*bbb.ev

        """ POWER ACROSS CORE BOUNDARY """
        iyc = iycore
        self.pbcorei += fluxfacy*(
            bbb.feiy[:,iyc] + (bbb.mi[0]/32)*(
                (bbb.up[bbb.ixm1, self.yy] + bbb.up)[:,iyc,0] \
                + (bbb.up[bbb.ixm1,self.yy] + bbb.up)[:, iyc+1,0] \
            )**2 * bbb.fniy[:,iyc,0] - bbb.cfvisy*0.125*com.sy[:,iyc]\
            * have(
                (bbb.visy[:,:,0]*com.gy)[:,iyc],
                (bbb.visy[:,:,0]*com.gy)[:,iyc+1]
            ) * ( \
                (bbb.up[bbb.ixm1,self.yy]+bbb.up)[:,iyc,0]**2 \
                - (bbb.up[bbb.ixm1,self.yy]+bbb.up)[:,iy,0]**2
        ))
        self.pbcoree += fluxfacy*bbb.feey[:,iyc]
        self.pbcorebd += fluxfacy*bbb.fniy[:,iyc,0]*bbb.ebind*bbb.ev

        for var in ['psepi', 'pbcoree', 'pbcorebd', 'psepbd', 'psepe',
            'pbcorei']:
            self.__dict__[var] = sum(self.__dict__[var]) 

        """ POWER INPUT FROM BIAS SUPPLY """
        # NOTE: Generalization to dnull by AH 25/04/01
        self.p_bias = 0
        for nx in range(com.nxpt):
            self.p_bias -= sum(
                bbb.fqx[com.ixrb[nx],1:com.ny+1]*(\
                        bbb.phi0r[1:com.ny+1, nx] - bbb.phi0l[1:com.ny+1, nx]
            ))

        """ TOTAL BIAS CURRENT """
        self.i_bias = sum(bbb.fqx[com.nx,1:com.ny+1])

        """ POWER FROM FIXED VOLUME SOURCES """
        self.p_e_vol = sum(bbb.pwrsore)
        self.p_i_vol = sum(bbb.pwrsori)

        if bbb.l_parloss <= 1e9:
            self.p_e_vol -= sum(\
                bbb.nuvl[:,:,0]*com.vol*bbb.ne*bbb.bcee*bbb.te
            )
            self.p_i_vol -= sum(
                bbb.nuvl[:,:,0]*com.vol*bbb.ni[:,:,0]*bbb.bcei*bbb.ti
            )

    
        """ POWER INCIDENT ON THE DIVERTOR PLATES """
        # Allow use of "old" or "new" switches for neutral energy loss


        # First get radiation power in pwr_plth and pwr_pltz
        self.sdrin = self.pwr_plth[:,0]+self.pwr_pltz[:,0]
        self.sdrout = self.pwr_plth[:,1]+self.pwr_pltz[:,1]


        # Plate faces: ixdivin (inner) and ixo (outer); next to the limiter in a limiter case. ixo is a local: this
        # used to write com.nx = ix_lim-1, which changed the run's grid size
        ixdivin=0
        ixo=com.nx
        iybegin=1
        if(com.islimon == 1) and (com.nyomitmx != 0):
           ixo = com.ix_lim-1
           ixdivin = com.ix_lim+1
           iybegin = com.iy_lims
        ixi=ixdivin
        ixineut=1
        divsl = slice(iybegin, com.ny+1)
        
        sxo = (com.sx/cos(com.angfx))[ixo, divsl]
        sxi = (com.sx/cos(com.angfx))[ixdivin, divsl]
        vxno = 0.25*sqrt(8*bbb.tg[ixo,divsl,0]/(pi*bbb.mg[0]))
        vxni = 0.25*sqrt(8*bbb.tg[1,divsl,0]/(pi*bbb.mg[0]))
        # KINETIC POWER
        for id in range(com.nfsp):
            if bbb.zi[id] > 0:
                self.sdiout[divsl,id] += 0.5*bbb.mi[id]\
                    *bbb.upi[ixo,divsl,id]**2*bbb.fnix[ixo,divsl,id]/sxo
                self.sdiin[divsl,id] -= 0.5*bbb.mi[id]\
                    *bbb.upi[ixdivin,divsl,id]**2*bbb.fnix[ixdivin,divsl,id]/sxi
            else:
                if bbb.ishymol:
                    self.sdiout[divsl,id] = 0.5*bbb.mi[id]*abs(\
                        bbb.up[ixo,divsl,id]**3*bbb.ni[ixo,divsl,id])/\
                        com.rrv[ixo,divsl]
                    self.sdiin[divsl,id] = 0.5*bbb.mi[id]*abs(\
                        bbb.up[ixdivin,divsl,id]**3*bbb.ni[ixdivin,divsl,id])/\
                        com.rrv[ixdivin,divsl]
                else:
                    self.sdiout[divsl,id] -= 0*(0.5*bbb.mi[id] \
                        *bbb.up[ixo,divsl,id]**2*bbb.fnix[ixo, divsl,id] \
                        )/sxo
                    self.sdiin[divsl,id] -= 0*(0.5*bbb.mi[id] \
                        *bbb.up[ixdivin,divsl,id]**2*bbb.fnix[ixdivin, divsl,id] \
                        )/sxi
        # VISCOUS POWER
        # AH: bbb.ckinfl treated as array, although it is double. Legacy switch?
        for id in range(com.nusp):
            self.sdiout[divsl,id] -= bbb.ckinfl*0.5*(
                    com.sx*bbb.visx[:,:,id]*com.gx
                )[ixo, divsl] * (
                    bbb.up[ixo,divsl,id]**2 - bbb.up[ixo-1, divsl,id]**2
                ) / sxo
            self.sdiin[divsl,id] += bbb.ckinfl*0.5 \
                    * com.sx[ixdivin,divsl]*bbb.visx[ixdivin+1,divsl,id]\
                    * com.gx[ixdivin+1, divsl] * (
                    bbb.up[ixdivin+1,divsl,id]**2 - bbb.up[ixdivin, divsl,id]**2
                ) / sxi
        # CONVECTIVE-CONDUCTIVE POWER
        self.sdiout[divsl,0] += bbb.feix[ixo,divsl]/sxo
        self.sdiin[divsl,0]  -= bbb.feix[ixdivin,divsl]/sxi 
        # BINDING POWER
        self.sbindout[divsl] += bbb.fnix[ixo,divsl,0]*bbb.ebind*bbb.ev / sxo
        self.sbindin[divsl] -= bbb.fnix[ixdivin,divsl,0] * bbb.ebind*bbb.ev / sxi
        # MOLECULAR POWER
        if ishymoleng==1:  #mol heat flux; drift eng small,<0
             self.sdmout[divsl] += bbb.fegx[ixo,divsl,1]/sxo
             self.sdmin[divsl] -= bbb.fegx[ixdivin,divsl,1]/sxi
        # IMPURITY BINDING ENERGY
        for id in range(com.nzdf):
            if (id == 0):
                id2min = com.nhsp
                id2max = id2min + com.nzsp[id] - 1
            else:
                id2min = com.nhsp+sum(com.nzsp[1:id-1])
                id2max = id2min + com.nzsp[id]-1
            for id2 in range(id2min, id2max+1):
                for id3 in range(bbb.znucl[id]):
                    ebindz = bbb.ebindz(id3, bbb.znucl[id2])
                    self.sbindzout[divsl] += bbb.fnix[ixo,divsl,id2] * \
                        ebindz*bbb.ev/sxo
                    self.sbindzin[divsl] -= bbb.fnix[ixdivin,divsl,id2] * \
                        ebindz*bbb.ev/sxi
        # NEUTRAL CONVECTION
        # TODO: replcae this with convective-conductive contribution?
        self.sneutout[divsl] = cenggpl*2.*vxno\
                *bbb.ng[ixo,divsl,0]*bbb.tg[ixo,divsl,0]
        self.sneutin[divsl] = cenggpl*2.*vxni\
                *bbb.ng[ixineut,divsl,0]*bbb.tg[ixineut,divsl,0]
        # ELECTRON POWER
        self.sdeout[divsl] += ( 
                bbb.feex[ixo,divsl] \
                +bbb.fqx[ixo,divsl]*(bbb.phi[ixo,divsl]-bbb.phi0r[divsl,0]) \
            ) / sxo 
        self.sdein[divsl]  -= ( 
                bbb.feex[ixdivin,divsl] \
                + .001*bbb.fqx[ixdivin,divsl]*(bbb.phi[ixdivin,divsl]-bbb.phi0l[divsl,0])\
            )/sxi
        # NOTE: No idea why there is a factor of 1e-3 here...
        # TOTAL DIVERTOR POWER
        self.sdtout += self.sdeout + sum(self.sdiout, axis=(1)) \
                + self.sbindout + self.sdmout + self.sbindzout[iy] \
                + self.pwr_plth[:,1] + self.pwr_pltz[:,1]
        self.sdtin += self.sdein + sum(self.sdiin, axis=(1)) \
                + self.sdmin + self.sbindin + self.sbindzin \
                + self.pwr_plth[:,0] + self.pwr_pltz[:,0]

        # INTEGRATE OVER PLATES
        self.pdiviout += sum(sum(self.sdiout[divsl], axis=(1))*sxo) 
        self.pdiveout += sum(self.sdeout[divsl]*sxo)
        self.pdivmout += sum(self.sdmout[divsl]*sxo)
        self.pdiviin  += sum(sum(self.sdiin[divsl], axis=(1))*sxi) 
        self.pdivein  += sum(self.sdein[divsl]*sxi)
        self.pdivmin  += sum(self.sdmin[divsl]*sxi)
        self.pbindout += sum(self.sbindout[divsl]*sxo)
        self.pbindzout += sum(self.sbindzout[divsl]*sxo)
        self.pbindin += sum(self.sbindin[divsl]*sxi)
        self.pbindzin += sum(self.sbindzin[divsl]*sxi)
        self.pneutout += 0*sum(self.sneutout[divsl]*sxo)  # included in self.pdiviout
        self.pneutin += 0.*sum(self.sneutin[divsl]*sxo)     # included in self.pdiviin
        self.pradhout += sum(self.pwr_plth[divsl,1]*sxo)
        self.pradzout += sum(self.pwr_pltz[divsl,1]*sxo)
        self.pradhin += sum(self.pwr_plth[divsl,0]*sxi)
        self.pradzin += sum(self.pwr_pltz[divsl,0]*sxi)
        # APPROXIMATE NEUTRAL THERMAL FLUXES  
        # NOTE: add convective-conductive flows here?
        if bbb.isupgon[0] == 1: # Approx. neutral energy flux
            self.sdnout[divsl] += self.sdiout[divsl,1] + ( \
                    com.sx[ixo,divsl]*bbb.hcxn[ixo,divsl]\
                    * com.gxf[ixo,divsl]*(\
                        bbb.ti[ixo,divsl]-bbb.ti[ixo+1,divsl]\
                    ) + 2.5*bbb.fnix[ixo,divsl,1]*bbb.ti[ixo+1,divsl] \
            ) / sxo
            self.sdnin[divsl] += self.sdiin[divsl,1] + ( \
                    com.sx[ixdivin,divsl]*bbb.hcxn[ixdivin,divsl]\
                    * com.gxf[ixdivin,divsl]*(\
                        bbb.ti[ixdivin,divsl]-bbb.ti[ixdivin+1,divsl]\
                    ) + 2.5*bbb.fnix[ixdivin,divsl,1]*bbb.ti[ixdivin,divsl]\
            ) / sxi
            self.pdivnout += sum(self.sdnout[divsl]*sxo)
            self.pdivnin += sum(self.sdnin[divsl]*sxi)

        # Fix up boundary values
        for var in ['sdtin', 'sdein', 'sdiin', 'sdtout', 'sdeout', 'sdiout']:
            self.__dict__[var][0] = self.__dict__[var][1]
            self.__dict__[var][-1] = self.__dict__[var][-2]

        #
        iywall=com.ny       # DEFINITION
        iypf=0
        #
        # power flow to vessel and private flux wall

        vynw = 0.25*sqrt(8*bbb.tg[:,iywall+1,0]/(pi*bbb.mg[0]))
        self.pwalli += fluxfacy*( \
                bbb.feiy[:,iywall] + 0.125*bbb.mi[0]*(\
                    bbb.up[bbb.ixm1,self.yy] + bbb.up  \
                )[:,iywall,0]**2 * bbb.fniy[:,iywall,0] \
                - bbb.cfvisy*0.125*com.sy[:,iywall]* have( \
                        (bbb.visy[:,:,0]*com.gy)[:,iywall],\
                        (bbb.visy[:,:,0]*com.gy)[:,iywall+1] \
                ) * ( \
                    (bbb.up[bbb.ixm1, self.yy] + bbb.up)[:,iywall+1, 0]**2 \
                    - (bbb.up[bbb.ixm1, self.yy] + bbb.up)[:,iywall, 0]**2 \
        ) )
        self.pwalle += fluxfacy*bbb.feey[:,iywall]
        self.pwallbd += fluxfacy*bbb.fniy[:,iywall,0]*bbb.ebind*bbb.ev
        self.pradhwall += fluxfacy*self.pwr_wallh*com.sy[:,iywall]
        self.pradzwall += fluxfacy*self.pwr_wallz*com.sy[:,iywall]
        self.sneutw += cenggw*2.*vynw*bbb.tg[:,com.ny+1,0]*com.sx[:,com.ny]
        self.pneutw += self.sneutw
        if ishymoleng == 1:  #molec temp eqn active
            self.pwallm += bbb.fegy[:,iywall,1]



        for xsl in [slice(0,com.ixpt1[0]+1), slice(com.ixpt2[0]+1, com.nx+1)]:
#           NOTE: tg species index was 1/0, assuming it should be 0
            vynpf = 0.25*sqrt(8*bbb.tg[xsl,0,0]/(pi*bbb.mg[0]))
            self.ppfi[xsl] -= fluxfacy*( \
                    bbb.feiy[xsl,iypf] - 0.125*bbb.mi[0]*( \
                        (bbb.up[bbb.ixm1,self.yy] + bbb.up)[xsl,iypf,0] \
                    )**2*bbb.fniy[xsl,iypf,0] + bbb.cfvisy*0.125\
                    * com.sy[xsl,iypf]*have( \
                        (bbb.visy[:,:,0]*com.gy)[xsl,iypf ],\
                        (bbb.visy[:,:,0]*com.gy)[xsl,iypf+1 ] \
                    ) * ( 
                        (bbb.up[bbb.ixm1,self.yy]+bbb.up)[xsl,iypf+1,0]**2 -
                        (bbb.up[bbb.ixm1,self.yy]+bbb.up)[xsl,iypf,0]**2 
            ) )
            self.ppfe[xsl] -= fluxfacy*bbb.feey[xsl,iypf]
            self.ppfbd[xsl] -= fluxfacy*bbb.fniy[xsl,iypf,0]*bbb.ebind*bbb.ev
#            self.pradhpf += fluxfacy*pwr_pfh[xsl]*com.sy[xsl,iywall]
#            self.pradzpf += fluxfacy*pwr_pfz[xsl]*com.sy[xsl,iywall]
            self.sneutpf[xsl] = cenggw*2.*vynpf*bbb.tg[xsl,0,0]*com.sx[xsl,0]
            self.pneutpf[xsl] += self.sneutpf[xsl]
            if ishymoleng==1:  #molec temp eqn active
                 self.ppfm[xsl] -= bbb.fegy[xsl,iypf,1]
            
            self.__dict__[var] = sum(self.__dict__[var])

        """ CALCULATE TOTAL POWER BALANCE """
        # TODO: is there any way to tidy this up?
        # E.g. calculate divergences for outflows only?
        #
        self.ptotpartin = \
                self.pdiviin + self.pdivein + self.pbindin \
                + self.pbindzin + self.pdivmin  ##self.pneutin
        self.ptotpartout = self.pdiviout + self.pdiveout \
                + self.pbindout + self.pbindzout + self.pdivmout  ##self.pneutout
        self.ptotpart = self.ptotpartin + self.ptotpartout  ##self.pneutout+self.pneutin
        self.ptotrad = self.pradhout + self.pradzout + self.pradhin \
                + self.pradzin
        #
        # Calculate power into plasma volume for normalizing factor in power balance
        self.pnormpb = 0.
        if self.ptotpartin > 0.:
            self.pnormpb += self.ptotpartin
        if self.ptotpartout < 0.:
            self.pnormpb += self.ptotpartout
        if self.pbcoree + self.pbcorei + self.pbcorebd + self.p_i_vol > 0.:
            self.pnormpb += self.pbcoree + self.pbcorei + self.pbcorebd + self.p_i_vol
        if self.p_i_vol+self.p_e_vol > 0.:
            self.pnormpb += self.p_i_vol + self.p_e_vol

        self.newpnormpb = 0
        for jx in range(com.nxpt):
            0

        #########################################################################
        # 2-D arrays for checking energy conservation, and for calculation of
        # ionization and radiation sources 

        self.ptotin = self.pbcoree + self.pbcorei \
                + self.p_i_vol + self.p_e_vol


        #########################################################################


        # Here particle power and radiation power are separate terms
        self.powbal = ( \
                self.pbcoree + self.pbcorei + self.pbcorebd \
                + self.p_i_vol + self.p_e_vol \
                - self.ptotpart - sum(self.pwalli) -sum(self.pwalle) -sum(self.pwallm) \
                - sum(self.pwallbd) - sum(self.ppfi) - sum(self.ppfe) - sum(self.ppfm) \
                - sum(self.ppfbd) - sum(self.pradimp) - self.pradfft - self.pradiz \
                - self.pradrc - self.prdiss - sum(self.pmomv) + self.pibirth \
                )/ self.pnormpb
        #for cases with no radial pwr input
        if (abs(self.pdivein+self.pdiviin) \
            > 10.*abs(self.ptotin)
        ):   
            self.powbal *= abs(self.ptotin)\
                /abs(self.pdivein+self.pdiviin)



    def balance_particles(self, redo=True):
        # converted into UeBalance by AH on March 25, 2025
        # balancee as of 22Dec21, now includes molecular energy fluxes to plate/walls
        # sdmin, sdmout, pwallm, and ppfm, as well as impurity ion binding energy
        # heating on plates (sbindzin, sbindzout) (GDP 11 June 2018).
        # As before, also ncludes neutral energy fluxes to plates and walls.
        #
        # added sbindzin, sbindzout, pbindzin, pbindzout	11 June 2018 (GDP)
        # TOTAL POWER AND PARTICLE FLOWS

        from uedge import bbb, com
        from numpy import sum, zeros
        
        if redo:
            self.engbal()

        #two ifs to be able to used old executables
#        if(com.islimon == 1) and (com.nyomitmx != 0):
#           com.nx = com.ix_lim-1
#           ixdivin = com.ix_lim+1
#           iybegin = com.iy_lims

        for var in ['igaswall', 'igaspf', 'igascr']:
            self.__dict__[var] = zeros((com.nx+2,com.ngsp))

        for var in ['iwall', 'ipf', 'icore']:
            self.__dict__[var] = zeros((com.nx+2,com.nfsp))

        for var in['idivout', 'idivin']:
            self.__dict__[var] = zeros((com.ny+2,com.nfsp, com.nxpt))
           
        for var in ['igasout', 'igasin']:
            self.__dict__[var] = zeros((com.ny+2,com.ngsp, com.nxpt))
  
        for var in ['igastot', 'igasdenom', 'isephyd']:
            self.__dict__[var] = 0

        for var in ['i_sat_outer', 'i_sat_inner']:
            self.__dict__[var] = zeros((com.nxpt))

        try:
           fluxfacy = bbb.fluxfacy
        except:
           fluxfacy=1.

        iywall=com.ny       # DEFINITION
        iypf=0
        self.iwall += fluxfacy*bbb.fniy[:,com.ny]
        self.igaswall += fluxfacy*bbb.fngy[:,com.ny]

        for ixp in range(com.nxpt):
            self.ipf[:com.ixpt1[ixp]+1] += \
                fluxfacy*bbb.fniy[:com.ixpt1[ixp]+1,0]
            self.igaspf[:com.ixpt1[ixp]+1] += \
                fluxfacy*bbb.fngy[:com.ixpt1[ixp]+1,0]
            self.ipf[com.ixpt2[ixp]+1:] += \
                fluxfacy*bbb.fniy[com.ixpt2[ixp]+1:,0]
            self.igaspf[com.ixpt2[ixp]+1:] += \
                fluxfacy*bbb.fngy[com.ixpt2[ixp]+1:,0]

            self.igascr[max(com.ixpt1[ixp]+1,0):com.ixpt2[ixp]+1] = \
                fluxfacy*bbb.fngy[max(com.ixpt1[ixp]+1,0):com.ixpt2[ixp]+1,0]
            self.icore[max(0,com.ixpt1[ixp]+1):com.ixpt2[ixp]+1] += \
                fluxfacy*bbb.fniy[max(0,com.ixpt1[ixp]+1):com.ixpt2[ixp]+1,0]
            self.isephyd = bbb.qe*sum(\
                bbb.fniy[max(com.ixpt1[ixp]+1,0):com.ixpt2[ixp]+1,com.iysptrx,0])

            """ ION SATURATION CURRENT """
            for ixp in range(com.nxpt): 
                self.i_sat_outer[ixp] += bbb.qe*bbb.zi[0]\
                                    *sum(bbb.fnix[com.ixrb[ixp],1:com.ny+1,0])
                self.i_sat_inner[ixp] += bbb.qe*bbb.zi[0]\
                                    *sum(bbb.fnix[com.ixlb[ixp],1:com.ny+1,0])
            # ion current to divertor plate
            self.idivout[1:-1,:,ixp] += bbb.fnix[com.ixrb[ixp],1:com.ny+1]
            self.idivin[1:-1,:,ixp] += bbb.fnix[com.ixlb[ixp],1:com.ny+1]
            self.igasout[1:-1,:,ixp] += bbb.fngx[com.ixrb[ixp],1:com.ny+1]
            self.igasin[1:-1,:,ixp] += bbb.fngx[com.ixlb[ixp],1:com.ny+1]
            if bbb.isupgon[1] == 0:
                 self.igasout[1:-1,0,ixp] = bbb.fnix[com.ixrb[ixp],1:com.ny+1,1]
                 self.igasin[1:-1,0,ixp] = bbb.fnix[com.ixlb[ixp],1:com.ny+1,1]

        # ion current to the core

        for var in [
            'idivout', 'idivin', 'igasout', 'igasin', 'icore', 'iwall',
            'igaswall', 'ipf', 'igaspf', 'igascr'
        ]:
            self.__dict__[var] *= bbb.qe

        self.i_vol = bbb.qe*sum(bbb.volpsor[:,:,0])
        if bbb.l_parloss <= 1e9:
          self.i_vol -= sum(bbb.nuvl[:,:,0]*com.vol*bbb.ni[:,:,0])*bbb.qe

        self.igastot += (sum(self.igasin - self.igasout) \
                + sum(-self.igaswall + self.igaspf + self.igascr) + self.i_vol)
        self.igasdenom += sum((self.igasin - self.igasout))

        if bbb.ishymol == 1:  # add id=2 case again because of 2 atoms/molecule
           self.igastot += self.igasin[:,1]-self.igasout[:,1]-self.igaswall[:,1] \
                        +self.igaspf[:,1]+ self.igascr[:,1]
           self.igasdenom += (self.igasin[:,1] - self.igasout[:,1])

        self.deligas = (self.igastot - sum(self.iion) - sum(self.irecomb) \
                -sum(self.icxgas)) / self.igasdenom

        # particle outflow from separatrix




    def print_balance_power(self, redo=True):
        from numpy import sum
        from uedge import bbb, com
        if redo:
            self.balance_power()
        print("\nPower Flow [Watts] from Core to Scrape-off Layer is:")
        print("   Total: {:.2e}".format(self.pbcorei + self.pbcoree + self.pbcorebd))
        print("   Ion contribution: {:.2e}".format(self.pbcorei))
        print("   Electron contribution: {:.2e}".format(self.pbcoree))
        print("   Binding energy contribution: {:.2e}".format(self.pbcorebd))
        print("\nPower Flow [Watts] over the separatrix to Scrape-off Layer is:")
        print("Power Flow [Watts] over the separatrix to Scrape-off Layer is:")
        print("   Total: {:.2e}".format(self.psepi + self.psepe + self.psepbd))
        print("   Ion contribution: {:.2e}".format(self.psepi))
        print("   Electron contribution: {:.2e}".format(self.psepe))
        print("   Binding energy contribution: {:.2e}".format(self.psepbd))
        #
        print("\nPower Input [Watts] from Fixed Volume Sources (Sinks):")
        print(f"   {self.p_i_vol}")
        print(f"   {self.p_e_vol}")
        #
        print("\nPower Flows [Watts] incident on Divertor Plates are:")
        print(" Inner plate:")
        print("   Total: {:.2e}".format(self.pdiviin+self.pdivein+self.pdivmin,self.pbindin+self.pneutin+self.pradhin+self.pradzin))
        print("   Ion contribution: {:.2e}".format(self.pdiviin))
        print("   Electron contribution: {:.2e}".format(self.pdivein))
        print("   Molecular contribution: {:.2e}".format(self.pdivmin))
        print("   Neutral atom contribution: {:.2e}".format(self.pneutin))
        print("   Binding energy contribution: {:.2e}".format(self.pbindin))
        print("   Hydrogenic radiation contribution: {:.2e}".format(self.pradhin))
        print("   Impurity radiation contribution: {:.2e}".format(self.pradzin))

        print(" Outer plate;")
        print("   Total: {:.2e}".format(self.pdiviout+self.pdiveout+self.pdivmout,self.pbindout+self.pneutout+self.pradhout+self.pradzout))
        print("   Ion contribution: {:.2e}".format(self.pdiviout))
        print("   Electron contribution: {:.2e}".format(self.pdiveout))
        print("   Molecular contribution: {:.2e}".format(self.pdivmout))
        print("   Neutral atom contribution: {:.2e}".format(self.pneutout))
        print("   Binding energy contribution: {:.2e}".format(self.pbindout))
        print("   Hydrogenic radiation contribution: {:.2e}".format(self.pradhout))
        print("   Impurity radiation contribution: {:.2e}".format(self.pradzout))

        print(" Totals for both plates:")
        print("   Total: {:.2e}".format(self.ptotpart + self.ptotrad))
        print("   Particle fluxes: {:.2e}".format(self.ptotpart))
        print("   Radiation: {:.2e}".format(self.ptotrad))

        if bbb.isupgon[0] == 1:
           print("\nEst. of pdiviout and pdivin from atoms (backscatter) [Watts]:")
           print("   Outer: {:.2e}".format(self.pdivnout))
           print("   Inner: {:.2e}".format(self.pdivnin))

        print("\nPower [W] lost via ionization & recombination radiation is:")
        print("   {:.2e}".format(sum(self.pradiz + self.pradrc)))
        
        print("\nPower [W] lost via recombination only (included in pradht above):")
        print("   {:.2e}".format(sum(self.pradrc)))

        print("\nPower [W] lost at ionization but carried as ion binding-energy:")
        print("   {:.2e}".format(sum(self.pbinde)))
        
        print("\nPower [W] gained by electrons in 3-body recombination (via binding eng):")
        print("   {:.2e}".format(sum(self.pbindrc)))
        
        if bbb.isimpon != 0:
           print("\nPower [W] lost via impurity radiation is:")
           id2=com.nhsp-1
           for id in range(com.nzdf):
              id2 += com.nzsp[id]
              print("  for nuclear charge = {};  Power = {}".format(bbb.znucl[id2], self.pradimpt[id]))
              print("  for fixed-fraction species;  Power = {:.2e}".format(self.pradfft))
           
           print("\nElectron Power [W] lost at impur. ioniz. but carried as binding-energy:")
           print("   {:.2e}".format(sum(self.pradzbind)))
        
        print("\nPower [W] lost via dissociation of molecules is:")
        print("   {:.2e}".format(sum(self.prdiss)))
        
        print("\nPower [W] gained by ions from initial Franck-Condon Energy:")
        print("   {:.2e}".format(sum(self.pibirth)))

        print("\nPower [W] lost in parallel momentum exhange via charge exchange:")
        print("   {:.2e}".format(sum(self.pmomv)))
        
        print("\nPower Flow [Watts] incident on Vessel Wall is:")
        print("   Outerwall_sum: {:.2e}".format(sum(self.pwalli + self.pwalle \
                        + self.pwallm + self.pwallbd + self.pradhwall \
                        + self.pradzwall + self.pneutw)))
        print("      pwalli: {:.2e}".format(sum(self.pwalli)))
        print("      pwalle: {:.2e}".format(sum(self.pwalle)))
        print("      pwallm: {:.2e}".format(sum(self.pwallm)))
        print("      pwallbd: {:.2e}".format(sum(self.pwallbd)))
        print("      pradhwall: {:.2e}".format(sum(self.pradhwall)))
        print("      pradzwall: {:.2e}".format(sum(self.pradzwall)))
        print("      pneutw: {:.2e}".format(sum(self.pneutw)))

        print("\nPower Flow [Watts] incident on Private Flux Wall is:")
        print("   PFwall_sum: {:.2e}".format(sum(self.ppfi + self.ppfe \
                        + self.ppfm + self.ppfbd + self.pneutpf)))
        print("      ppfi: {:.2e}".format(sum(self.ppfi)))
        print("      ppfe: {:.2e}".format(sum(self.ppfe)))
        print("      ppfm: {:.2e}".format(sum(self.ppfm)))
        print("      ppfbd: {:.2e}".format(sum(self.ppfbd)))
        print("      pneutpf: {:.2e}".format(sum(self.pneutpf)))

        print("\nPower Balance: (Pin-Pout)/Pin")
        print("    {:.2e}".format(self.powbal))
        print(50*"=")


    def print_balance_particles(self, redo=True):
        from numpy import sum
        from uedge import bbb, com
        if redo:
            self.balance_particles()

        icore = sum(self.icore, axis=(0))
        print("\nParticle Flow [Amps] from Core to Scrape-off Layer is:")
        for id in range(com.nfsp):
           if bbb.zi[id] > 0:
              print("  for nuclear charge = {}; ion charge = {}".format(bbb.znucl[id],bbb.zi[id]))
              print("  icore = {:.2e}\n".format(icore[id]))

        igascr = sum(self.igascr, axis=(0))
        for id in range(com.ngsp):
           print("  for gas species = {}; igascr = {:.2e}".format(id, igascr[id]))
        print("  hydrogen ion current at separatrix, isephyd = {:.2e}".format(self.isephyd))
        #
        print("\nCurrent from Fixed Volume Source (Sinks) [Amps]:")
        print("  ion current, i_vol = ", self.i_vol)
        #
        print("\nIonization current [Amps] created by re-ionization of gas is:")

        for id in range(com.ngsp):
           print("  for gas species = {}; iion = {:.2e}".format(id, sum(self.iion[id])))
        print("\nRecomb. current [Amps] from ions --> gas by electron-ion recombination:")

        for id in range(com.ngsp):
           print("  for gas species = {}; irecomb = {:.2e}".format(id, sum(self.irecomb[id])))

        print("\nCharge exchange current [Amps] from ions --> gas by iter-species cx:")

        for id in range(com.ngsp):
           print("  for gas species = {}; icxgas = {:.2e}".format(id, sum(self.icxgas[id])))

        print("\nParticle Flow [Amps] incident on Divertor Plate is:")

        idivin = sum(self.idivin, axis=(0,2))
        idivout = sum(self.idivout, axis=(0,2))
        for id in range(com.nfsp):
           if bbb.zi[id] > 0:
              print("  for nuclear charge = {}; ion charge = {}".format(bbb.znucl[id], bbb.zi[id]))
              print("  idivin = {:.2e}   idivout = {:.2e}\n".format(idivin[id], idivout[id]))
         
        print("Neutral Flow [Amps] away from Divertor Plate is:")

        igasin = sum(self.igasin, axis=(0,2))
        igasout = sum(self.igasout, axis=(0,2))
        for id in range(com.ngsp):
           print("  for gas species = {}; igasin = {:.2e},  igasout = {:.2e}".format(id,  igasin[id], igasout[id]))

        print("\nParticle Flow [Amps] incident on Vessel Wall is:")
        for id in range(com.nfsp):
           print("  for ion species = {}; iwall = {:.2e}".format(id, sum(self.iwall[id],axis=(0))))

        for id in range(com.ngsp):
           print("  for gas species = {}; igaswall = {:.2e}".format(id, sum(self.igaswall[id], axis=(0))))


        print("\nParticle Flow [Amps] incident on Private Flux Wall is:")
        for id in range(com.nfsp):
           print("  for ion species = {}; ipf = {:.2e}".format(id, sum(self.ipf[id],axis=(0))))

        for id in range(com.ngsp):
           print("  for gas species = {}; igaspf = {:.2e}".format(id, sum(self.igaspf[id],axis=0)))


        print("\nParticle Balance for Neutrals: (Iinput-Itotal)/Iinput")
        print("    {:.2e}".format(self.deligas))
        print(50*"=")
        #

    def print_peak_values(self, redo = True):
        from uedge import bbb, com
        if redo:
            self.balance_power()
            self.balance_particles()
        print("\nPeak electron temperatures [eV] on divertor plates")
        print("    Outer: {:.2e}".format(max(bbb.te[com.nx,1:com.ny+1])/bbb.ev))
        print("    Inner: {:.2e}".format(max(bbb.te[1,1:com.ny+1])/bbb.ev))
        #
        print("\nPeak ion temperatures [eV] on divertor plates")
        print("    Outer: {:.2e}".format(max(bbb.ti[com.nx,1:com.ny+1])/bbb.ev))
        print("    Inner: {:.2e}".format(max(bbb.ti[1,1:com.ny+1])/bbb.ev))
        #
        print("\nPeak power flux [MW/m**2] on divertor plates")
        print("    Outer: {:.2e}".format(1.e-6*max(self.sdtout[1:com.ny+1])))
        print("    Inner: {:.2e}".format(1.e-6*max(self.sdtin[1:com.ny+1])))
        #
        print("\nPeak ion densities [m**(-3)] on divertor plates")
        print("    Outer: {:.2e}".format(max(bbb.ni[com.nx,1:com.ny+1,0])))
        print("    Inner: {:.2e}".format(max(bbb.ni[1,1:com.ny+1,0])))
        #
        print("\nPeak gas densities [m**(-3)] on divertor plates")
        print("    Outer: {:.2e}".format(max(bbb.ng[com.nx,1:com.ny+1,0])))
        print("    Inner: {:.2e}".format(max(bbb.ng[1,1:com.ny+1,0])))
        print(50*"=")

    
    # The output arrays of each Fortran diagnostic routine. UeBalance's port of a routine stores each of them as an
    # attribute of the same name and shape, so a script changes only `bbb.` to the UeBalance object.
    FORTRAN_OUTPUTS = {
        'engbal': [
            'fetx', 'fety', 'engerr', 'pmloss', 'pmpot', 'pmrada', 'pmradm', 'peirad', 'pmomv', 'pvmomcx',
            'iion', 'irecomb', 'icxgas', 'iion_tot', 'irecomb_tot', 'icxgas_tot', 'pradrc', 'pradiz', 'pradht',
            'prdiss', 'pibirth', 'pbinde', 'pbindrc', 'pradzbind', 'pradimp', 'pradimpt', 'pradfft',
        ],
        'pradpltwl': ['pwr_plth', 'pwr_pltz', 'pwr_wallh', 'pwr_wallz', 'pwr_pfwallh', 'pwr_pfwallz'],
        'plateflux': [
            'gdilb', 'gdirb', 'engilb', 'engirb', 'sdrlb', 'sdrrb', 'sdilb', 'sdirb', 'sdelb', 'sderb',
            'sbindlb', 'sbindrb', 'sdtlb', 'sdtrb',
        ],
        'wallflux': ['gwalli', 'engwalli', 'swallr', 'swalli', 'swalle', 'swbind', 'swallt', 'spfwallr'],
        'outwallflux': [
            'ue_part_fluxelb', 'ue_part_fluxerb', 'ue_part_fluxeyi', 'ue_part_fluxeyo',
            'ue_part_fluxh2p1lb', 'ue_part_fluxh2p1rb', 'ue_part_fluxh2p1yi', 'ue_part_fluxh2p1yo',
            'ue_part_fluxh2lb', 'ue_part_fluxh2rb', 'ue_part_fluxh2yi', 'ue_part_fluxh2yo',
            'ue_heat_fluxelb', 'ue_heat_fluxerb', 'ue_heat_fluxeyi', 'ue_heat_fluxeyo',
            'ue_heat_fluxh2p1lb', 'ue_heat_fluxh2p1rb', 'ue_heat_fluxh2p1yi', 'ue_heat_fluxh2p1yo',
            'ue_heat_fluxh2lb', 'ue_heat_fluxh2rb', 'ue_heat_fluxh2yi', 'ue_heat_fluxh2yo',
            'ue_mean_engelb', 'ue_mean_engerb', 'ue_mean_engeyi', 'ue_mean_engeyo',
            'ue_mean_engh2p1lb', 'ue_mean_engh2p1rb', 'ue_mean_engh2p1yi', 'ue_mean_engh2p1yo',
            'ue_mean_engh2lb', 'ue_mean_engh2rb', 'ue_mean_engh2yi', 'ue_mean_engh2yo',
            'ue_pot_engh2p1lb', 'ue_pot_engh2p1rb', 'ue_pot_engh2p1yi', 'ue_pot_engh2p1yo',
        ],
    }


    def compare_fortran(self, routines=None, pwrin=1.0):
        """ Runs each Fortran diagnostic (bbb.engbal(pwrin), bbb.pradpltwl(), ...) and then its UeBalance port at
        the current state, and returns {routine: {array: difference}} (see difference()).

        engbal with bbb.ishosor = 1 overwrites bbb.prad and bbb.pradz with volume averages: they are put back
        before the port runs (which overwrites them again), and both results are compared as 'prad', 'pradz'.
        outwallflux is not callable from Python: its reference is the ue_* arrays as the last bbb.exmain() with
        bbb.isoutwall = 1 left them, so compare it before anything evaluates pandf again.
        """
        from uedge import bbb
        from numpy import array

        if routines is None:
            routines = list(self.FORTRAN_OUTPUTS)
        result = {}
        for name in routines:
            outputs = list(self.FORTRAN_OUTPUTS[name])
            overwritten = []
            if (name == 'engbal') and (bbb.ishosor == 1):
                overwritten = ['prad', 'pradz', 'psor_tmpov']
            before = {var: array(getattr(bbb, var)).copy() for var in overwritten}
            if name == 'engbal':
                bbb.engbal(pwrin)
            elif name != 'outwallflux':
                getattr(bbb, name)()
            reference = {var: self._fortran_value(var) for var in outputs + overwritten}
            for var in overwritten:
                getattr(bbb, var)[...] = before[var]
            result[name] = {}
            if not hasattr(self, name):
                result[name]['(port)'] = {'error': 'no UeBalance.' + name}
                continue
            try:
                if name == 'engbal':
                    self.engbal(pwrin)
                else:
                    getattr(self, name)()
            except Exception as e:
                result[name]['(port)'] = {'error': '{}: {}'.format(type(e).__name__, e)}
                continue
            for var in outputs + overwritten:
                if var in overwritten:
                    port = array(getattr(bbb, var))
                elif var in self.__dict__:
                    port = self.__dict__[var]
                else:
                    result[name][var] = {'error': 'not set by UeBalance.' + name}
                    continue
                if reference[var] is None:
                    if array(port).size == 0:
                        result[name][var] = self.difference(port, port)
                    else:
                        result[name][var] = {'error': 'Fortran array unallocated'}
                    continue
                result[name][var] = self.difference(port, reference[var])
        return result


    @staticmethod
    def _fortran_value(var):
        """ A copy of bbb.<var>, or None when the Fortran array is unallocated (for instance a zero-size
        dimension such as pradimp's ngsp-1 with one gas species). """
        from uedge import bbb
        from numpy import array
        try:
            return array(getattr(bbb, var)).copy()
        except Exception:
            return None


    @staticmethod
    def difference(port, reference):
        """ The difference of a port's array from the Fortran's: largest absolute difference 'abs', largest
        Fortran magnitude 'ref', their ratio 'rel', the largest elementwise relative difference 'rel_elem' (over
        the cells where the Fortran value is not 0), and 'nonfinite', the cells where only one of the two is inf
        or nan. A shape mismatch gives 'error'. """
        from numpy import asarray, isnan, isfinite, abs, where, errstate

        port = asarray(port, dtype=float)
        reference = asarray(reference, dtype=float)
        if port.shape != reference.shape:
            return {'error': 'shape {} (Fortran {})'.format(port.shape, reference.shape)}
        same = (port == reference) | (isnan(port) & isnan(reference))
        with errstate(invalid='ignore'):
            dif = where(same, 0.0, abs(port - reference))
        nonfinite = int((~isfinite(dif)).sum())
        dif = where(isfinite(dif), dif, 0.0)
        ref = abs(where(isfinite(reference), reference, 0.0))
        out = {'abs': float(dif.max(initial=0.0)), 'ref': float(ref.max(initial=0.0)), 'nonfinite': nonfinite}
        if out['ref'] > 0:
            out['rel'] = out['abs'] / out['ref']
        else:
            out['rel'] = 0.0 if out['abs'] == 0 else float('inf')
        nonzero = ref > 0
        out['rel_elem'] = float((dif[nonzero] / ref[nonzero]).max(initial=0.0))
        return out


    @staticmethod
    def print_comparison(result):
        """ Prints compare_fortran's result, one line per array. """
        print('{:12s} {:20s} {:>10s} {:>10s} {:>10s} {:>10s} {:>4s}'.format(
            'routine', 'array', 'max|dif|', 'max|ref|', 'rel', 'rel_elem', 'nonf'))
        for name, arrays in result.items():
            for var, d in arrays.items():
                if 'error' in d:
                    print('{:12s} {:20s} {}'.format(name, var, d['error']))
                else:
                    print('{:12s} {:20s} {:10.3e} {:10.3e} {:10.3e} {:10.3e} {:4d}'.format(
                        name, var, d['abs'], d['ref'], d['rel'], d['rel_elem'], d['nonfinite']))


    def balancee_new(self):
        self.engbal()
        self.pradpltwl()
        self.balance_power(redo=False)
        self.balance_particles(redo=False)
        self.print_balance_power(redo=False)
        self.print_balance_particles(redo=False)
        self.print_peak_values(redo=False)

 
    def balancee(self):
        self.engbal()
        self.pradpltwl()
        self.balance_power(redo=False)
        self.balance_particles(redo=False)
        self.print_balance_power(redo=False)
        self.print_balance_particles(redo=False)
        self.print_peak_values(redo=False)

        
        '''

c-------------------------------------------------------------------------c

      subroutine plateflux

      Implicit none

c ... Calc particle & heat fluxes to divertor plates
c ... Use as diagnostic called from BASIS/Python parser (alt. to balancee)

      Use(Dim)            # nx,ny
      Use(Comgeo)         # sx,vol,gx,gxf
      Use(Noggeo)         # angfx
      Use(Phyvar)         # pi, ev
      Use(Postproc)       # pwr_plth,Pwr_pltz,sdel,rb;sdil,rb; sdbindl,rb,
                          # sdtl,rb;gdil,rd
      Use(Xpoint_indices) # ixlb, ixrb
      Use(Compla)         # mi,ni,up,te,ti
      Use(Comflo)         # fnix,feex,feix
      Use(Conduc)         # visx,hcxn
      Use(UEpar)          # ebind
      Use(Bcond)          # ckinfl
      Use(Parallv)        # nxg,nyg
      Use(Poten)          # phi0l,phi0r

c  Local variables
      integer iu,jx,id,ixi,ixo 
      #Former Aux module variables
      integer ix,iy
      real tempvo,tempvi
      real pdivilb(1:nxpt),pdivirb(1:nxpt),pdivelb(1:nxpt),
     .     pdiverb(1:nxpt)
      real pbindlb(1:nxpt),pbindrb(1:nxpt),pdivnlb(1:nxpt),
     .     pdivnrb(1:nxpt)
      real sdilbd(0:ny+1,1:nfsp,1:nxpt),sdirbd(0:ny+1,1:nfsp,1:nxpt)
      real sdnlb(0:ny+1,1:nxpt),sdnrb(0:ny+1,1:nxpt)
      real sxi(0:ny+1,1:nxpt),sxo(0:ny+1,1:nxpt)

########################################
# First do the particle flux
##############################################################
      do jx=1,nxpt
        ixi=ixlb(jx)	# ixi=0
        ixo=ixrb(jx)	# ixo=nx
        do iy=1,ny+1
          sxo(iy,jx) = sx(ixo,iy)/(cos(angfx(ixo,iy)))
          sxi(iy,jx) = sx(ixi,iy)/(cos(angfx(ixi,iy)))
          do id = 1, nfsp
	    gdilb(iy,id,jx) = -fnix(ixi,iy,id)/sxi(iy,jx)
	    gdirb(iy,id,jx) =  fnix(ixo,iy,id)/sxo(iy,jx)
            engilb(iy,id,jx) = (2.*ti(ixi,iy)/ev + zi(id)*
     .                          (phi(ixi,iy)-phi0l(iy,jx)) )
            engirb(iy,id,jx) = 2.*ti(ixo+1,iy)/ev + zi(id)*
     .                          (phi(ixo+1,iy)-phi0r(iy,jx))
          enddo
        enddo
      enddo

# Fix corner boundary values
      do jx = 1, nxpt
        do id = 1, nfsp
          gdilb(0,id,jx) =     gdilb(1,id,jx)
          gdilb(ny+1,id,jx) =  gdilb(ny,id,jx)
          gdirb(0,id,jx) =     gdirb(1,id,jx)
          gdirb(ny+1,id,jx) =  gdirb(ny,id,jx)
          engilb(0,id,jx) =    engilb(1,id,jx)
          engilb(ny+1,id,jx) = engilb(ny,id,jx)
          engirb(0,id,jx) =    engirb(1,id,jx)
          engirb(ny+1,id,jx) = engirb(ny,id,jx)
        enddo
      enddo

#######################################
# Now do the heat flux
##############################################################
#

# Get radiation power in pwr_plth and pwr_plt
      call pradpltwl

# Fill radiation heat flux arrays and initialize tot powers
      do jx = 1, nxpt
        pdivirb(jx) = 0.
        pdiverb(jx) = 0. 
        pdivilb(jx) = 0. 
        pdivelb(jx) = 0. 
        pbindrb(jx) = 0. 
        pbindlb(jx) = 0. 
        do iy = 0, ny+1
          iu = 2*(jx/2)+1  # iu/iu+1 gives "odd/even" plates (in/out)
          sdrlb(iy,jx) = pwr_plth(iy,iu)+pwr_pltz(iy,iu)
          sdrrb(iy,jx) = pwr_plth(iy,iu+1)+pwr_pltz(iy,iu+1)
        enddo
      enddo

# here the sds are ion and electron poloidal power fluxes in W/m**2
      do jx=1,nxpt
        ixi=ixlb(jx)	# ixi=0
        ixo=ixrb(jx)	# ixo=nx
        do iy=1,ny+1
          sdirb(iy,jx) = 0.
          sdilb(iy,jx) = 0.
          do id = 1, nfsp
           if (zi(id) .gt. 0) then
	    sdirbd(iy,id,jx) = ( 0.5*mi(id)*upi(ixo,iy,id)**2*
     .                           fnix(ixo,iy,id) )/sxo(iy,jx)
	    sdilbd(iy,id,jx) = (-0.5*mi(id)*upi(ixi,iy,id)**2*
     .                           fnix(ixi,iy,id) )/sxi(iy,jx)
           else    # note: upi=0 for neutral species; use up instead
	    sdirbd(iy,id,jx) = ( 0.5*mi(id)*up(ixo,iy,id)**2*
     .                           fnix(ixo,iy,id) )/sxo(iy,jx)
	    sdilbd(iy,id,jx) = (-0.5*mi(id)*up(ixi,iy,id)**2*
     .                           fnix(ixi,iy,id) )/sxi(iy,jx)
           endif
           sdirb(iy,jx) = sdirb(iy,jx) + sdirbd(iy,id,jx)
           sdilb(iy,jx) = sdilb(iy,jx) + sdilbd(iy,id,jx)
         enddo
         do id = 1, nusp      # note: up neutral species in nonzero
           tempvo =  - ckinfl*0.5*sx(ixo,iy)*visx(ixo,iy,id)*gx(ixo,iy)*
     .               ( up(ixo,iy,id)**2 - up(ixo-1,iy,id)**2 ) /sxo(iy,jx)
	   tempvi =  + ckinfl*0.5*sx(ixi,iy)*visx(ixi+1,iy,id)*gx(ixi+1,iy)*
     .                ( up(ixi+1,iy,id)**2 - up(ixi,iy,id)**2 ) / sxi(iy,jx)
	   sdirbd(iy,id,jx) = sdirbd(iy,id,jx) + tempvo
	   sdirb(iy,jx) = sdirb(iy,jx) + tempvo
	   sdilbd(iy,id,jx) = sdilbd(iy,id,jx) + tempvi
	   sdilb(iy,jx) = sdilb(iy,jx) + tempvi
         enddo
         sdirb(iy,jx) = sdirb(iy,jx) + feix(ixo,iy)/sxo(iy,jx)
         sbindrb(iy,jx) =  fnix(ixo,iy,1) * ebind*ev / sxo(iy,jx)
         sderb(iy,jx) =  ( feex(ixo,iy)+fqx(ixo,iy)*
     .                     (phi(ixo+1,iy)-phi0r(iy,jx)) )/sxo(iy,jx)
         sdtrb(iy,jx) = sderb(iy,jx) + sdirb(iy,jx) + sbindrb(iy,jx)
         sdilb(iy,jx) = sdilb(iy,jx) - feix(ixi,iy)/sxi(iy,jx) 
         sbindlb(iy,jx) = -fnix(ixi,iy,1) * ebind*ev / sxi(iy,jx)
         sdelb(iy,jx) = -( feex(ixi,iy)+fqx(ixi,iy)*
     .                     (phi(ixi  ,iy)-phi0l(iy,jx)) )/sxi(iy,jx)
         sdtlb(iy,jx) = sdelb(iy,jx) + sdilb(iy,jx) + sbindlb(iy,jx)
         pdivirb(jx) = pdivirb(jx) + sdirb(iy,jx)*sxo(iy,jx)
         pdiverb(jx) = pdiverb(jx) + sderb(iy,jx)*sxo(iy,jx)
         pdivilb(jx) = pdivilb(jx) + sdilb(iy,jx)*sxi(iy,jx)
         pdivelb(jx) = pdivelb(jx) + sdelb(iy,jx)*sxi(iy,jx)
         pbindrb(jx) = pbindrb(jx) + sbindrb(iy,jx)*sxo(iy,jx)
         pbindlb(jx) = pbindlb(jx) + sbindlb(iy,jx)*sxi(iy,jx)
         if (isupgon(1).eq.1) then    # Approx. neutral energy flux
	   sdnrb(iy,jx)=sdirbd(iy,jx,2) + ( sx(ixo,iy)*hcxn(ixo,iy)*
     .                    gxf(ixo,iy)*(ti(ixo,iy)-ti(ixo+1,iy)) + 
     .   		  2.5*fnix(ixo,iy,2)*ti(ixo+1,iy) ) / sxo(iy,jx)
	   sdnlb(iy,jx)=sdilbd(iy,jx,2) - ( sx(ixi,iy)*hcxn(ixi,iy)*
     .                    gxf(ixi,iy)*(ti(ixi,iy)-ti(ixi+1,iy)) + 
     .                    2.5*fnix(ixi,iy,2)*ti(ixi  ,iy) ) / sxi(iy,jx)
	   pdivnrb(jx) = pdivnrb(jx) + sdnrb(iy,jx)*sxo(iy,jx)
	   pdivnlb(jx) = pdivnlb(jx) + sdnlb(iy,jx)*sxi(iy,jx)
        endif
        enddo  # end do-loop for iy=1,ny+1
      enddo  # end do-loop for jx=1,nxpt

# Fix corner boundary values
      do jx = 1, nxpt
         sdtlb(0,jx) = sdtlb(1,jx)
         sdtlb(ny+1,jx) = sdtlb(ny,jx)
         sdelb(0,jx) = sdelb(1,jx)
         sdelb(ny+1,jx) = sdelb(ny,jx)
         sdilb(0,jx) = sdilb(1,jx)
         sdilb(ny+1,jx) = sdilb(ny,jx)
         sdrlb(ny+1,jx) = sdrlb(ny,jx)
         sdtrb(0,jx) = sdtrb(1,jx)
         sdtrb(ny+1,jx) = sdtrb(ny,jx)
         sderb(0,jx) = sderb(1,jx)
         sderb(ny+1,jx) = sderb(ny,jx)
         sdirb(0,jx) = sdirb(1,jx)
         sdirb(ny+1,jx) = sdirb(ny,jx)
         sdrrb(ny+1,jx) = sdrrb(ny,jx)
      enddo

      return
      end
******* end of subroutine plateflux *******
c-------------------------------------------------------------------------c

      subroutine wallflux

      Implicit none

c ... Calc particle & heat fluxes to outer wall surfaces; only PF rad flux?
c ... Use as diagnostic called from BASIS/Python parser (alt. to balancee)


      Use(Dim)            # nx,ny,nxpt
      Use(Comgeo)         # sy
      Use(Phyvar)         # pi, ev
      Use(Postproc)       # pwr_wallh, Pwr_wallz
                          # swallr, swalli, swalle, swbind, swallt
                          # spfwallr
      Use(Compla)         # mi,ni,up,te,ti
      Use(Comflo)         # fniy,feey,feiy
      Use(UEpar)          # ebind

c  Local variables
      integer jx,id,ixi,ixo,ip
      #Former Aux module variables
      integer ix,iy
      real pwallr,pwalli,pwalle,pwbind
      real swallid(0:nx+1,nfsp)

########################################
# First do the wall particle flux
##############################################################
      do ix = 1, nx
        do id = 1, nfsp
	  gwalli(ix,id) = fniy(ix,ny,id)/sy(ix,ny)
          engwalli(ix,id) = 2.*ti(ix,ny+1)/ev + zi(id)*phi(ix,ny+1)
        enddo
      enddo

# Fix corner boundary values
      do id = 1, nfsp
        gwalli(0,id) = gwalli(1,id)
        gwalli(nx+1,id) = gwalli(nx,id)
        engwalli(0,id) = engwalli(1,id)
        engwalli(nx+1,id) = engwalli(nx,id)
      enddo

#######################################
# Now do the wall heat flux
##############################################################
#
# Initialize total powers (local use only)
      pwallr = 0.
      pwalli = 0.
      pwalle = 0.
      pwbind = 0.

# Get radiation power in pwr_plth and pwr_plt
      call pradpltwl

# Fill radiation heat flux arrays
      do ix = 0, nx+1
	swallr(ix) = pwr_wallh(ix) + pwr_wallz(ix)
        do ip = 1, nxpt
          spfwallr(ix,ip) = pwr_pfwallz(ix,ip)+pwr_pfwallh(ix,ip)
        enddo
      enddo

# swalls are ion and electron radial power fluxes in W/m**2
      do ix = 1, nx
        swalli(ix) = 0.
        do id = 1, nfsp
          if (zi(id) .gt. 0) then
            swallid(ix,id) = ( 0.5*mi(id)*upi(ix,ny,id)**2*
     .                        fniy(ix,ny,id) )/sy(ix,ny)
          else    # note: upi=0 for neutral species; use up instead
	    swallid(ix,id) = ( 0.5*mi(id)*up(ix,ny,id)**2*
     .                         fniy(ix,ny,id) )/sy(ix,ny)
          endif
          swalli(ix) = swalli(ix) + swallid(ix,id)
        enddo
        swalli(ix) = swalli(ix) + feiy(ix,ny)/sy(ix,ny)
        swbind(ix) = fniy(ix,ny,1) * ebind*ev / sy(ix,ny)
        swalle(ix) = (feey(ix,ny)+fqy(ix,ny)*phi(ix,ny+1) )/sy(ix,ny)
        swallt(ix) = swalle(ix) + swalli(ix) + swbind(ix) + swallr(ix)
        pwallr = pwallr + swallr(ix)*sy(ix,ny)
        pwalle = pwalle + swalle(ix)*sy(ix,ny)
        pwalli = pwalli + swalli(ix)*sy(ix,ny)
        pwbind = pwbind + swbind(ix)*sy(ix,ny)
      enddo  # end do-loop for ix=1,nx

# Fix corner boundary values
      swallr(0) = swallr(1)
      swalli(0) = swalli(1)
      swalle(0) = swalle(1)
      swbind(0) = swbind(1)
      swallt(0) = swallt(1)
      swallr(nx+1) = swallr(nx)
      swalli(nx+1) = swalli(nx)
      swalle(nx+1) = swalle(nx)
      swbind(nx+1) = swbind(nx)
      swallt(nx+1) = swallt(nx)

      return
      end
******* end of subroutine wallflux *******
c-------------------------------------------------------------------------c

    '''


def checkbal(routines=None, pwrin=1.0):
    """ Compares the Fortran diagnostics (bbb.engbal, ...) with their UeBalance ports at the current state and
    prints the largest difference of every output array (UeBalance.compare_fortran). Returns the comparison. """
    bal = UeBalance()
    result = bal.compare_fortran(routines=routines, pwrin=pwrin)
    bal.print_comparison(result)
    return result
