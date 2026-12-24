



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
        """ Port of the Fortran engbal(pwrin) (bbb/oderhs.m, removed at T464-18 step 7): the total energy flow through each cell face, the local
        power-balance error, and the ionization, recombination and radiation totals of the interior cells
        (ix = ixlb+1..ixrb of each mesh region, iy = 1..ny). Attributes are named and shaped as the Fortran's
        Postproc arrays; cells the Fortran does not set stay 0.

        fetx, fety [W]           total energy flow through the x face (ix+1/2) and the y face (iy+1/2) of cell
                                 (ix,iy), for ix = ixlb..ixrb, iy = 0..ny
        engerr [-]               (net inflow - peirad - prad vol) / |pwrin| of each interior cell (the Fortran
                                 also subtracted png2ni, which nothing set: 0, removed with it)
        pmloss, pmpot, pmrada, pmradm, peirad [W], pmomv [W]    per interior cell
        iion, irecomb, icxgas (ngsp,) [A], iion_tot, irecomb_tot, icxgas_tot [A]
        pradrc, pradiz, pradht, prdiss, pibirth, pbinde, pbindrc, pradzbind, pradfft, pvmomcx [W]
        pradimp (nzspmx+1, ngsp-1), pradimpt (ngsp,) [W]

        With bbb.ishosor = 1 it first overwrites bbb.prad and bbb.pradz with their volume averages, as the
        Fortran does; every call averages them again, so a caller runs engbal once per state. Known defects
        of the Fortran are kept (a like-for-like port); engbal_corrected is the corrected balance.
        """
        from uedge import bbb, com, aph
        from numpy import zeros, where

        nx, ny = com.nx, com.ny
        ixm1, ixp1 = bbb.ixm1, bbb.ixp1
        up = bbb.up
        ev = bbb.ev

        if bbb.ishosor == 1:
            # Volume-average prad and each impurity charge state's pradz in place, as the Fortran does
            self._volavenv(bbb.prad, bbb.psor_tmpov)
            for jz in range(com.ngsp - com.nhgsp):
                for iimp in range(com.nzsp[jz] + 1):
                    self._volavenv(bbb.pradz[:, :, iimp, jz], bbb.psor_tmpov)

        # Total energy flow through the faces of each mesh region (_engbal_flows)
        self.fetx, self.fety = self._engbal_flows()

        # Interior cells (ix = ixlb+1..ixrb, iy = 1..ny): the Fortran sets the per-cell arrays and sums only there.
        # Whole-grid arrays below; cell selects the interior cells (sums over a[cell] run in the Fortran's cell
        # order of the old gather, ix-major)
        cell = self._engbal_cells()
        vol = com.vol

        def interior(a):
            """ a per-cell array of the interior cells, 0 elsewhere """
            return where(cell, a, 0.)

        # peirad: electron and ion energy lost to radiation, ionization and dissociation; the binding energy is
        # in eeli but carried by the ions
        psordis2 = bbb.psordis[:, :, 1]
        emolia = bbb.emolia
        self.pmloss = interior((1-bbb.ismolcrm)*bbb.cnsor*(bbb.ediss*ev*(0.5*psordis2)
                                                         + bbb.ceisor*bbb.eion*ev*psordis2)
                               + bbb.ismolcrm*bbb.cnsor*(bbb.cmesori*(emolia[:, :, 0] + emolia[:, :, 1])
                                                         + bbb.cmesore*bbb.edisse))
        self.pmpot = zeros((nx+2, ny+2))
        self.pmrada = zeros((nx+2, ny+2))
        self.pmradm = zeros((nx+2, ny+2))
        if bbb.ishymol == 1:    # ng(,,2) is H2 only when ishymol = 1 (AIUE-151)
            for pm, rate in ((self.pmpot, 22), (self.pmrada, 23), (self.pmradm, 24)):
                for i, j in zip(*cell.nonzero()):
                    pm[i, j] = bbb.ismolcrm*bbb.ng[i, j, 1]*com.vol[i, j] \
                        * aph.sv_crumpet(bbb.te[i, j], bbb.ne[i, j], rate)
        psor0, psorrg0 = bbb.psor[:, :, 0], bbb.psorrg[:, :, 0]
        self.peirad = interior(bbb.cnsor*(bbb.erliz + bbb.erlrc + bbb.ebind*ev*psor0
                                          - bbb.ebind*ev*psorrg0 + self.pmloss))

        # pmomv: power exchanged between ions and atoms by the parallel flow (0 for inertial atoms)
        self.pmomv = zeros((nx+2, ny+2))
        if bbb.isupgon[0] == 0:
            ngtg = bbb.ng[:, :, 0]*bbb.tg[:, :, 0]
            iyg = self._iy_grid()
            up0 = up[:, :, 0]
            self.pmomv = interior(
                bbb.cngmom[0]*up0*com.sx*com.rrv*(ngtg[ixp1, iyg] - ngtg)
                + bbb.cmwall[0]*0.125*bbb.mi[0]*(up0 + up0[ixm1, iyg])**2*bbb.ng[:, :, 0]
                * bbb.nucx[:, :, 0]*vol)
        self.pvmomcx = self.pmomv[cell].sum()

        J, Jm = slice(1, ny+1), slice(0, ny)
        fetx, fety = self.fetx, self.fety
        engerr = (fetx[ixm1[:, J], self._iy_grid()[:, J]] - fetx[:, J] + fety[:, Jm] - fety[:, J]
                  - self.peirad[:, J])/abs(pwrin)
        if bbb.isimpon != 0:
            engerr = engerr - bbb.prad[:, J]*vol[:, J]/abs(pwrin)
        self.engerr = zeros((nx+2, ny+2))
        self.engerr[:, J] = where(cell[:, J], engerr, 0.)

        # Ionization, recombination and charge-exchange currents per gas species (not the molecules)
        self.iion = zeros(com.ngsp)
        self.irecomb = zeros(com.ngsp)
        self.icxgas = zeros(com.ngsp)
        for igsp in range(com.ngsp):
            if (bbb.ishymol == 0) or (igsp != 1):
                self.iion[igsp] = -(bbb.cnsor*bbb.qe*bbb.psorg[:, :, igsp][cell]).sum()
                self.irecomb[igsp] = -(bbb.cnsor*bbb.qe*bbb.psorrg[:, :, igsp][cell]).sum()
                self.icxgas[igsp] = -(bbb.qe*bbb.psorcxg[:, :, igsp][cell]).sum()
        self.iion_tot = self.iion.sum()
        self.irecomb_tot = self.irecomb.sum()
        self.icxgas_tot = self.icxgas.sum()

        # Hydrogen radiation, binding energy, dissociation and Franck-Condon totals
        volc = vol[cell]
        psordis2c = psordis2[cell]
        psor0c = psor0[cell]
        cold = bbb.ccoldsor*bbb.ng[:, :, 0][cell]*(1.5*bbb.ti[cell] - bbb.eion*ev)*bbb.nucx[:, :, 0][cell]*volc
        self.pradrc = (bbb.cnsor*bbb.erlrc[cell]).sum()
        self.pradiz = ((bbb.eeli[cell] - bbb.ebind*ev)*psor0c).sum()
        self.pbinde = (bbb.ebind*ev*psor0c).sum()
        self.pbindrc = (bbb.ebind*ev*psorrg0[cell]).sum()
        self.prdiss = ((1-bbb.ismolcrm)*(bbb.ediss*ev*(0.5*psordis2c))
                       + bbb.ismolcrm*bbb.cmesore*bbb.edisse[cell]).sum()
        self.pibirth = ((1-bbb.ismolcrm)*(bbb.ceisor*bbb.eion*ev*psordis2c - cold)
                        + bbb.ismolcrm*(bbb.ceisor*bbb.cmesore*(emolia[:, :, 0][cell] + emolia[:, :, 1][cell])
                                        - cold)).sum()
        self.pradht = self.pradiz + self.pradrc

        # Impurity radiation: fixed fraction (isimpon 2, 7) or per charge state (isimpon > 2)
        self.pradfft = 0.
        if bbb.isimpon in (2, 7):
            self.pradfft = (bbb.pradcff[cell]*volc).sum()
        self.pradimp = zeros((com.nzspmx+1, com.ngsp-1))
        self.pradimpt = zeros(com.ngsp)
        self.pradzbind = 0.
        if bbb.isimpon > 2:
            pradz = bbb.pradz
            for jz in range(com.ngsp - com.nhgsp):
                for iimp in range(com.nzsp[jz] + 1):
                    self.pradimp[iimp, jz] = (pradz[:, :, iimp, jz][cell]*volc).sum()
                self.pradimpt[jz] = self.pradimp[:com.nzsp[jz]+1, jz].sum()
            self.pradzbind = ((bbb.pwrze[cell] - bbb.prad[cell])*volc).sum()


    def calc_engerr(self, pwrin=1, redo=True):
        """ engerr is set by engbal(pwrin); kept for scripts that call calc_engerr. """
        self.engbal(pwrin)


    @staticmethod
    def _iy_grid():
        """ the iy index of every cell, shape (nx+2, ny+2), for gathers such as a[ixm1, iy] """
        from uedge import com
        from numpy import arange, broadcast_to
        return broadcast_to(arange(com.ny+2)[None, :], (com.nx+2, com.ny+2))


    @staticmethod
    def _engbal_cells():
        """ engbal's interior cells (ix = ixlb+1..ixrb of each mesh region, iy = 1..ny) as a mask (nx+2, ny+2) """
        from uedge import com
        from numpy import zeros
        cell = zeros((com.nx+2, com.ny+2), bool)
        for jx in range(com.nxpt):
            cell[com.ixlb[jx]+1:com.ixrb[jx]+1, 1:com.ny+1] = True
        return cell


    def _engbal_flows(self, parts=False):
        """ engbal's total energy flow through the faces of each mesh region (ix = ixlb..ixrb, iy = 0..ny; 0 on the
        other faces): fetx, fety [W], thermal (feex + feix, feey + feiy) plus, for each of the nusp momentum
        species, the parallel kinetic energy flow 1/2 m upi^2 fnix (y: (mi/32)(four-point upi)^2 fniy), minus the
        viscous flow of 1/2 upi^2 (x: the mean of the face's two neighbouring cell gradients; y: the difference of
        visy (upi^2) across the face) and minus upi fmixy (x). A plate face takes the one-sided viscous flow (sum over
        nfsp, up) when ckinfl != 1, not on a closed core row (T440). Computed on the whole grid, then kept on the
        region faces (the Fortran's loops).

        parts=True returns (fetx, fety, parts) with parts = {name: (x, y)} the four parts on the same faces:
        'thermal', 'kinetic', 'viscous' (the flow, sign as in fetx), 'fmixy' (x only, -upi fmixy).
        """
        from uedge import bbb, com
        from numpy import zeros, cos, arange, where

        nx, ny, nxpt = com.nx, com.ny, com.nxpt
        ixm1, ixp1 = bbb.ixm1, bbb.ixp1
        mi, upi, up = bbb.mi, bbb.upi, bbb.up
        sx, sy, gx, gyf, angfx = com.sx, com.sy, com.gx, com.gyf, com.angfx
        fnix, fniy, fmixy, visx, visy = bbb.fnix, bbb.fniy, bbb.fmixy, bbb.visx, bbb.visy
        cfvisx, cfvisy = bbb.cfvisx, bbb.cfvisy
        atoms_inertial = bbb.isupgon[0] == 1
        zi = bbb.zi

        # Faces iy = 0..ny of every column ix; ix1 = ixm1(ix,iy) for both rows iy and iy+1, as the Fortran
        J, Jp = slice(0, ny+1), slice(1, ny+2)
        iy = arange(0, ny+1)[None, :]
        ix1 = ixm1[:, J]
        ix2 = ixp1[:, J]
        c1 = cos(0.5*(angfx[ix1, iy] + angfx[:, J]))
        c2 = cos(0.5*(angfx[:, J] + angfx[ix2, iy]))
        sxJ, gxJ, gx2 = sx[:, J], gx[:, J], gx[ix2, iy]
        syJ, gyfJ = sy[:, J], gyf[:, J]
        fetx = zeros((nx+2, ny+1))
        fety = zeros((nx+2, ny+1))
        if parts:
            kex, key, vx, vy, fmx = (zeros((nx+2, ny+1)) for _ in range(5))
        for id in range(com.nusp):
            u = upi[:, :, id]
            u0, u0p = u[:, J], u[:, Jp]
            u1, u1p = u[ix1, iy], u[ix1, iy+1]
            u2 = u[ix2, iy]
            if atoms_inertial and (zi[id] == 0):
                # inertial atoms: visy is a corner value, so the face (ix,iy+1/2) takes the mean of its two
                # corners (T449)
                eta_dup2dy = 0.25*0.5*(visy[:, J, id] + visy[ix1, iy, id])*((u1p + u0p)**2 - (u1 + u0)**2)
            else:
                eta_dup2dy = 0.25*(visy[:, Jp, id]*(u1p + u0p)**2 - visy[:, J, id]*(u1 + u0)**2)
            ke_y = (mi[id]/32)*(u1 + u0 + u1p + u0p)**2*fniy[:, J, id]
            v_y = cfvisy*0.5*syJ*gyfJ*eta_dup2dy
            fety = fety + ke_y - v_y
            ke_x = 0.5*mi[id]*u0**2*fnix[:, J, id]
            v_x = cfvisx*0.25*sxJ*(visx[:, J, id]*gxJ*c1*(u0**2 - u1**2) + visx[ix2, iy, id]*gx2*c2*(u2**2 - u0**2))
            fm_x = u0*fmixy[:, J, id]
            fetx = fetx + ke_x - v_x
            fetx = fetx - fm_x
            if parts:
                kex, key, vx, vy, fmx = kex + ke_x, key + ke_y, vx - v_x, vy - v_y, fmx - fm_x

        # Keep the region faces; thermal flows added there
        out_x = zeros((nx+2, ny+2))
        out_y = zeros((nx+2, ny+2))
        face = zeros((nx+2, ny+1), bool)
        for jx in range(nxpt):
            face[com.ixlb[jx]:com.ixrb[jx]+1] = True
        out_y[:, J] = where(face, fety + bbb.feey[:, J] + bbb.feiy[:, J], 0.)
        out_x[:, J] = where(face, fetx + bbb.feex[:, J] + bbb.feix[:, J], 0.)
        if parts:
            def keep(a):
                b = zeros((nx+2, ny+2))
                b[:, J] = where(face, a, 0.)
                return b
            p = dict(thermal=(keep(bbb.feex[:, J] + bbb.feix[:, J]), keep(bbb.feey[:, J] + bbb.feiy[:, J])),
                     kinetic=(keep(kex), keep(key)), viscous=(keep(vx), keep(vy)),
                     fmixy=(keep(fmx), zeros((nx+2, ny+2))))

        # A plate face takes the one-sided viscous flux when ckinfl != 1, not on a closed core row (T440)
        if abs(bbb.ckinfl - 1.) > 1.e-10:
            iy = arange(0, ny+1)
            for jx in range(nxpt):
                ixt, ixr = com.ixlb[jx], com.ixrb[jx]
                ixt1, ixr1 = ixt + 1, ixr - 1
                plate = ~self._closed_face(ixr, iy)
                ke_t, ke_r, v_t, v_r = (zeros(iy.shape) for _ in range(4))
                fetx_t = zeros(iy.shape)
                fetx_r = zeros(iy.shape)
                for id in range(com.nfsp):
                    k_t = 0.5*mi[id]*up[ixt, iy, id]**2*fnix[ixt, iy, id]
                    w_t = bbb.ckinfl*0.5*sx[ixt, iy]*visx[ixt1, iy, id]*gx[ixt1, iy] \
                        * (up[ixt1, iy, id]**2 - up[ixt, iy, id]**2)
                    k_r = 0.5*mi[id]*up[ixr, iy, id]**2*fnix[ixr, iy, id]
                    w_r = bbb.ckinfl*0.5*sx[ixr, iy]*visx[ixr, iy, id]*gx[ixr, iy] \
                        * (up[ixr, iy, id]**2 - up[ixr1, iy, id]**2)
                    fetx_t = fetx_t + k_t - w_t
                    fetx_r = fetx_r + k_r - w_r
                    ke_t, ke_r, v_t, v_r = ke_t + k_t, ke_r + k_r, v_t - w_t, v_r - w_r
                fetx_t = fetx_t + bbb.feex[ixt, iy] + bbb.feix[ixt, iy]
                fetx_r = fetx_r + bbb.feex[ixr, iy] + bbb.feix[ixr, iy]
                out_x[ixt, iy] = where(plate, fetx_t, out_x[ixt, iy])
                out_x[ixr, iy] = where(plate, fetx_r, out_x[ixr, iy])
                if parts:
                    for (ix, ke, v) in ((ixt, ke_t, v_t), (ixr, ke_r, v_r)):
                        p['kinetic'][0][ix, iy] = where(plate, ke, p['kinetic'][0][ix, iy])
                        p['viscous'][0][ix, iy] = where(plate, v, p['viscous'][0][ix, iy])
                        p['fmixy'][0][ix, iy] = where(plate, 0., p['fmixy'][0][ix, iy])
        if parts:
            return out_x, out_y, p
        return out_x, out_y


    def engbal_corrected(self, pwrin=1.0):
        """ The corrected total-energy balance (T464-18 step 8): engbal's per-cell power-balance error, with the
        defects of the Fortran engbal (findings T464-9 (a)-(h)) corrected: every flow and source of the energy
        residuals is counted, so each cell's error is what the energy equations hold besides flows and sources, their
        work terms (below). engbal (the exact copy) is not changed or called; this method neither calls bbb.engbal
        nor changes bbb (with bbb.ishosor = 1 engbal overwrites prad and pradz, this does not). It equals
        tools/yolo/kinetic.py's residual-based engerr_like; its difference to kinetic.py's -R (the momentum side's
        work) is the kinetic energy and viscous flow forms and -div(phi J) - J.E (T464-9: d_KE, d_V, d_EM).

        The total energy is that of the electrons, the ions and, with weight w, of the gas species that have an
        energy equation: w = 1 - cftiexclg for the atoms (gas 0; their share cftiexclg is in the ion equation),
        1 for the other gas species, 0 where istgon = 0. Per interior cell (ix = ixlb+1..ixrb, iy = 1..ny, as
        engbal):

            engerr_c = (net inflow of fetx_c, fety_c + sum of engsrc_c) / |pwrin|

        fetx_c, fety_c [W]   the corrected total energy flow through the x face (ix+1/2) and y face (iy+1/2), on
                             engbal's faces (ix = ixlb..ixrb, iy = 0..ny):
                               thermal feex + feix (feey + feiy) and the parallel kinetic energy flow, as engbal;
                               the viscous flow of the parallel momentum: engbal's in x, the plate boundary
                               condition's at the plates, the momentum equation's radial flux in y (below);
                               - upi fmixy in x, as engbal, not at the plates; the electric potential energy flow
                               phi J; w times the gas energy flows fegx, fegy; fluxfacy on every y flow
        engsrc_c {name: [W]} the energy sources of the residuals, each per interior cell (a loss is < 0)
        engerr_c [-]         per interior cell, and engerr_c_tot [-], its sum
        engcorr {name: [-]}  what each correction changes in engbal's engerr, per interior cell (/|pwrin|):
                             engerr (engbal, no ishosor averaging) + sum of engcorr = engerr_c
        engcorr_tot {name: [-]} their sums over the cells

        The corrections (engcorr's names; the residual term each one pairs with):
          'fluxfacy on y flows'      engbal leaves out fluxfacy; the residuals take every radial flux times
                                     fluxfacy (pandf_plasma_energy.m:1183, :1187; resmo, e.g.
                                     pandf_plasma_momentum.m:936) (h)
          'phi J flow'               -div(phi J), J = fqx, fqy (the potential equation's currents,
                                     pandf_potencur.m); engbal's jdote is commented out (oderhs.m:3168). With
                                     div J = 0 it is J.E, which the electron equation holds through seec (a)
          'gas energy flows'         w times -div(fegx, fegy), the gas energy residual reseg
                                     (pandf_gas_energy.m:368) (b)
          'plate viscous flow'       at each plate face the ion energy boundary condition's viscous flow
                                     ckinfl*kfeix (totfeixl/totfeixr, pandf_boundary.m:3470, :4240), one-sided with
                                     the plate's own up, in place of engbal's: at ckinfl = 1 engbal averages two cell
                                     gradients, one of them the guard's (up there = the plate's), half of kfeix;
                                     engbal's -upi fmixy there goes too (the boundary condition has none) (g). On a
                                     symmetry plane (isfixlb/isfixrb = 2, up = 0 on the face) both are 0. Fixed
                                     values (isfix = 1), an ion energy BC other than ibctipl/ibctipr = 1, or the ti
                                     equation off at the plate cell (istion, istionxy) keep engbal's
          'radial viscous flow'      the radial viscous flux of the momentum equations, fmiy's viscous part
                                     -cony (up(iy+1) - up(iy)) (fd2tra at zero flow, isnonog's face values; atoms x
                                     cfneutdiv cfneutdiv_fmg, as resmo, pandf_plasma_momentum.m:936) times the
                                     corner up, the mean of the two corners of each face, in place of engbal's
                                     -0.5 sy gyf d(visy upi^2)/dy, which has visy inside the difference and makes a
                                     flow where visy jumps, as to a guard row (f)
          'sinks: engbal's removed'  + peirad + png2ni (+ prad vol, isimpon != 0): engbal's sink list goes; its
                                     peirad counts the ions' ionization share, png2ni is never set, prad is the
                                     volume-averaged radiation with ishosor = 1 (c, d, h)
          one entry per source, engsrc_c's names: the sources of resee + resei + w reseg, in place of engbal's
                                     sinks (d, e): pwrze (not prad), the ions' Franck-Condon seid and ctsor
                                     (missing in engbal), the external, background and Monte Carlo sources, ...

        Not in engsrc_c, so they make the error: the work terms of the energy equations whose counterpart is a work
        term of the momentum equations, not a flow (tools/yolo/kinetic.py's kind-3 parts): v.grad p of the electrons,
        ions and atoms (seec, seic, calc_srcmod), the electron friction heating (seec), the viscous heating wvh
        (resei, reseg), the ion-atom relative-flow heating seik (resei) and w0 seak (reseg) with its cfnidh2 form
        seidh (resei), w0 seadh (reseg), the gas v.grad pg (segc, cvgpg). Their sum with the momentum side's work
        is the energy the discretisation does not conserve (T464-9, T464-17), except for the model terms that have
        no counterpart in the momentum equations (below).
        The relative-flow heating's two halves (pandf_plasma_energy.m:803 seik, :823 seak; in resei :1215 and
        reseg, pandf_gas_energy.m:489), seik + (1 - cftiexclg) seak, add up for any cftiexclg (istgon(1) = 1,
        cfneut = cfneutsor_ei = cfnidh = 1, mg(1) = mi(1), cfticx = cfupcx, cfneutsor_mi = 1) to
        1/2 m (u_i - u_a)^2 (psor + psorrg + 2 psicx): the parallel kinetic energy that the ion-atom momentum
        exchange (ionization, recombination, CX; pandf_plasma_momentum.m xp_mom_ia :982, :1002) removes, so both
        halves are work terms (T464-18c; checked on the owner's DIII-D case, cftiexclg = 0, istgon(1) = 1: away
        from the plate cells the parallel part, with the exchange sources' 1/2 m u^2 S, closes against the
        exchange work to 2e-5 (fold on) and 3e-4 (fold off) of P_core, where w0 seak's parallel part is 5e-3; in
        the plate cells the plate face's momentum row is a BC; counting that face's exchange work, half to the
        plate cell, lowers the remainder from 0.65 / 0.53 to 0.14 / 0.12 % of P_core, not booked here). The cfnidh2
        form seidh + seadh adds up to the same (with weight w0 on seadh, only at cftiexclg = 0) and is booked
        alike (reasoned; cfnidh2 = 0 in every case run). Their cross-field parts (cfnidhgy, cfnidhg2 = 1: the
        atoms' vy, v2) are work too, of another pair (T464-18d): the diffusive parts of vy, v2 are the gas
        closure's velocities (pandf_gas_continuity.m ng_cf_y_pg, ng_cf_x_pg; no cross-field momentum equation),
        whose force balance -grad pg = mg ng nu L v on each face (nu = nuix + vtn/lgmax, L the flux limiter
        (1 + qr^2)^(1/2), stored as flimgy, flimgx) makes the atoms' cross-field v.grad pg (segc, cvgpg)
        -mg ng nu L v^2. With isgpgyfix = 1 (default, T464-18 / issue 495) and ineudif = 2 segc's radial term
        divides the face pressure difference by dynog (pandf_gas_energy.m:75; it multiplied, which left dynog^2
        of the term, about 1e-5; other ineudif have no face pressures and no radial term), and the heating's
        cross-field part is 1/2 m L v^2 (psor + psorrg + 2 psicx) with v^2 L averaged over the cell's two faces
        of each direction (pandf_plasma_energy.m, the loop after seik's), so both halves of the pair carry the
        same limiter on the same faces (the force balance as written holds with cdifg = 1, isgasdc = 0 and
        rld2dyg = 0). What stays in the error is the
        model's: the heating takes the rates (psor + psorrg + 2 psicx) where the closure takes nu (ionization's
        1/2 m v^2 psor has no closure counterpart with fnuizx = 0, and the closure's vtn/lgmax drag no heating),
        and the atom flux's parts that are not the closure's velocity (the ions' uu through cngflox, the
        non-orthogonal fngxy, the parallel projection's limiter). On the owner's DIII-D case, at the same state,
        the radial pair goes from +4.2 to +1.05 % of P_core and the binormal from -3.5 to -0.8 % (T495 data);
        isgpgyfix = 0 restores the earlier form, whose radial heating had no v.grad pg to pair with.
        On the x faces whose flux the code zeroes (atom_fx_zero: the symmetry plane, the limiter face, the
        double-null split face ixrb(1)+1) the heating's v2 term and segc's x term are 0 with isgpgyfix = 1 (T495); the
        other boundary faces (iy = 0, ny, the plates) carry the closure's flux, which the boundary rows constrain.
        The molecular dissociation drift heating (cfnidhdis; a source here) has no closure partner (the closure's nu
        has no dissociation drag), so it takes no L: with isgpgyfix = 1 and ineudif = 2 its speeds are the rms of
        the same face speeds (vy, vyg on the y faces iy-1, iy; v2, uuxg on the x faces ixm1, ix; T495).
        With istgon(1) = 0 and cftiexclg < 1, (1 - cftiexclg) seak enters no equation and the error holds it.
        Known limits: the radial viscous flux is fd2tra's at zero flow (with methu's y digit 4 or 5 or cfupwsm > 0
        the momentum equation's diffusion also depends on the flow); with isnfmiy = 1 the X-point faces' fmiy is
        0, as the momentum equation's, and its X-point flux is not added; the seev, seiv sources (always 0) are
        not included.
        """
        from uedge import bbb, com
        from numpy import zeros, where, arange, exp

        nx, ny, nxpt = com.nx, com.ny, com.nxpt
        ngsp, nusp, nisp = com.ngsp, com.nusp, com.nisp
        ixm1, ixp1 = bbb.ixm1, bbb.ixp1
        up, mi, zi, ev = bbb.up, bbb.mi, bbb.zi, bbb.ev
        vol, sx, gx = com.vol, com.sx, com.gx
        fluxfacy = bbb.fluxfacy
        cftiexclg = bbb.cftiexclg
        iyg = self._iy_grid()
        J, Jm = slice(1, ny+1), slice(0, ny)
        cell = self._engbal_cells()
        cellJ = cell[:, J]
        face = zeros((nx+2, ny+2), bool)            # engbal's faces: ix = ixlb..ixrb, iy = 0..ny
        for jx in range(nxpt):
            face[com.ixlb[jx]:com.ixrb[jx]+1, 0:ny+1] = True

        def inflow(fx, fy):
            """ net inflow of the face flows into each interior cell, (nx+2, ny+2), 0 outside """
            out = zeros((nx+2, ny+2))
            out[:, J] = where(cellJ, fx[ixm1[:, J], iyg[:, J]] - fx[:, J] + fy[:, Jm] - fy[:, J], 0.)
            return out

        def on_faces(a):
            return where(face, a, 0.)

        # Gas weights in the total energy
        istgon = bbb.istgon
        w = [0.]*ngsp
        for k in range(ngsp):
            if istgon[k] == 1:
                w[k] = (1. - cftiexclg) if k == 0 else 1.

        # ---------------------------------------------------------------------------------------------------
        # Flows: engbal's parts, then the corrected ones
        # ---------------------------------------------------------------------------------------------------
        fx_eb, fy_eb, part = self._engbal_flows(parts=True)
        zero = zeros((nx+2, ny+2))
        flows = {}                                  # name: (x, y) of the corrected flow, fluxfacy included
        flows['thermal'] = (part['thermal'][0], fluxfacy*part['thermal'][1])
        flows['kinetic'] = (part['kinetic'][0], fluxfacy*part['kinetic'][1])

        # The x boundary faces ixlb, ixrb of each mesh region (iy = 1..ny), not on a closed core row:
        #  - a plate (isfixlb/isfixrb = 0) with the ion energy BC ibctipl/ibctipr = 1: the BC's viscous flow
        #    ckinfl*kfeix (pandf_boundary.m:3355-3362 left, :4120-4127 right, in totfeixl :3470, totfeixr :4240; the
        #    momentum species ifld = 1..nusp, atoms x cftiexclg) and no -upi fmixy;
        #  - a symmetry plane (isfixlb/isfixrb = 2, up = 0 on the face): no viscous or fmixy flow;
        #  - otherwise (fixed values, isfix = 1, or another ion energy BC) engbal's flow.
        vis_x = part['viscous'][0].copy()
        fmx = part['fmixy'][0].copy()
        visx, cfvcsx = bbb.visx, bbb.cfvcsx
        iy = arange(1, ny+1)
        for jx in range(nxpt):
            plate = ~self._closed_face(com.ixrb[jx], iy)
            for side in ('l', 'r'):
                if side == 'l':
                    isfix, ibcti = bbb.isfixlb[jx], bbb.ibctipl
                    ixf = com.ixlb[jx]
                    i0 = ixf                        # the plate face's own up (ixt) and the next face (ixt1)
                    i1 = ixp1[ixf, iy]
                    iv = i1
                else:
                    isfix, ibcti = bbb.isfixrb[jx], bbb.ibctipr
                    ixf = ixm1[com.ixrb[jx]+1, iy]  # ixt1, the plate face; ixt2 the next face inward
                    i0 = ixm1[ixf, iy]
                    i1 = ixf
                    iv = ixf
                if isfix == 2:
                    vis_x[ixf, iy] = where(plate, 0., vis_x[ixf, iy])
                    fmx[ixf, iy] = where(plate, 0., fmx[ixf, iy])
                    continue
                if (isfix != 0) or (ibcti != 1) or (bbb.istion != 1):
                    continue
                # the BC holds kfeix only where the ti row is on at the plate cell (ixlb, ixrb+1)
                plate_ti = plate & (bbb.istionxy[com.ixlb[jx] if side == 'l' else com.ixrb[jx]+1, iy] == 1)
                kf = zeros(ny)
                for f in range(nusp):
                    c = cftiexclg if zi[f] == 0. else 1.
                    kf = kf - c*cfvcsx[f]*0.5*sx[ixf, iy]*visx[iv, iy, f]*gx[iv, iy]*(up[i1, iy, f]**2
                                                                                  - up[i0, iy, f]**2)
                vis_x[ixf, iy] = where(plate_ti, bbb.ckinfl*kf, vis_x[ixf, iy])
                fmx[ixf, iy] = where(plate_ti, 0., fmx[ixf, iy])
        flows['fmixy'] = (fmx, zero)

        # Radial viscous flux of the momentum equations: fmiy's viscous part at zero flow (fd2tra, pos = 1: the
        # y face (ix,iy+1/2) of the momentum cell at the x face ix), times the corner up; each cell face (ix,iy+1/2)
        # takes the mean of its two corners ixm1(ix,iy) and ix
        Jf = slice(0, ny+1)
        iyf = arange(0, ny+1)[None, :]
        vis_y = zeros((nx+2, ny+2))
        fmiy_v = self._fmiy_viscous()
        for f in range(nusp):
            u = up[:, :, f]
            fmiyv = fmiy_v[:, :, f]
            c = 1. if zi[f] > 1e-20 else bbb.cfneutdiv*bbb.cfneutdiv_fmg
            corner = c*fmiyv*0.5*(u[:, Jf] + u[:, 1:ny+2])
            vis_y[:, Jf] = vis_y[:, Jf] + 0.5*(corner[ixm1[:, Jf], iyf] + corner)
        vis_y = on_faces(vis_y)
        flows['viscous'] = (vis_x, fluxfacy*vis_y)

        # Electric potential energy flow phi J (phi at the face: the mean of its two cells)
        phi = bbb.phi
        em_x = on_faces(0.5*bbb.fqx*(phi[ixp1, iyg] + phi))
        em_y = zeros((nx+2, ny+2))
        em_y[:, Jf] = 0.5*bbb.fqy[:, Jf]*(phi[:, 1:ny+2] + phi[:, Jf])
        em_y = on_faces(em_y)
        flows['phi J'] = (em_x, fluxfacy*em_y)

        # Gas energy flows of the species with an energy equation (no fluxfacy: reseg has none)
        gas_x, gas_y = zeros((nx+2, ny+2)), zeros((nx+2, ny+2))
        if any(w):
            fegx, fegy = bbb.fegx, bbb.fegy
            for k in range(ngsp):
                if w[k]:
                    gas_x = gas_x + w[k]*fegx[:, :, k]
                    gas_y = gas_y + w[k]*fegy[:, :, k]
        flows['gas'] = (on_faces(gas_x), on_faces(gas_y))

        self.fetx_c = sum(a[0] for a in flows.values())
        self.fety_c = sum(a[1] for a in flows.values())

        # ---------------------------------------------------------------------------------------------------
        # Sources of resee + resei + w reseg (each the residual's own expression; a loss is < 0)
        # ---------------------------------------------------------------------------------------------------
        src = {}
        te, ti, ne, ng, tg = bbb.te, bbb.ti, bbb.ne, bbb.ng, bbb.tg
        psor, psorrg, psordis = bbb.psor, bbb.psorrg, bbb.psordis
        cfn_ei = bbb.cfneut*bbb.cfneutsor_ei
        # electrons' atomic losses: ionization, recombination, hydrogen radiation, dissociation
        # (pandf_plasma_energy.m:1203); replaces engbal's peirad, which holds the ions' binding-energy share
        src['atomic electron losses vsoree'] = bbb.vsoree.copy()
        if bbb.isimpon >= 2:
            # impurity radiation as the electrons lose it (pandf_plasma_energy.m:1261), not engbal's prad
            src['impurity radiation -cnimp pwrze vol'] = -bbb.cnimp*bbb.pwrze*vol
            src['background electron source pwrebkg vol'] = bbb.pwrebkg*vol
        src['background ion source pwribkg vol'] = bbb.pwribkg*vol                 # :1340
        src['external sources pwrsore + pwrsori'] = bbb.pwrsore + bbb.pwrsori      # :1166, :1171
        src['volume loss nuvl (bcee, bcei)'] = -bbb.nuvl[:, :, 0]*vol*ne*(bbb.bcee*te + bbb.bcei*ti)  # :1168, :1173
        if bbb.ifixsrc != 0:                    # ni_src_fixed (pandf_plasma_continuity.m:763-768), in seic, seec
            xg = com.xcs[:, None]
            yg = com.yyc[None, :]
            src['fixed Gaussian sources ifixsrc'] = vol*bbb.a1i*ev*exp(-bbb.b1i*(xg - bbb.xxsrc)**2) \
                * exp(-bbb.c1i*(yg - bbb.yysrc)**2) + vol*bbb.a1e*ev*exp(-bbb.b1e*(xg - bbb.xxsrc)**2) \
                * exp(-bbb.c1e*(yg - bbb.yysrc)**2)
        if bbb.cmneut != 0:                     # Monte Carlo neutrals (:1167, :1172)
            src['Monte Carlo neutral sources uesor'] = bbb.cmneut*(bbb.cmneutsor_ee*bbb.uesor_te
                                                                   + bbb.cmneutsor_ei*bbb.uesor_ti)
        if bbb.get_neutral_moments and bbb.cmneutdiv_feg != 0:   # :1192-1193 (ions), pandf_gas_energy.m (atoms)
            src['Monte Carlo neutral energy seg_ue'] = (cftiexclg + (w[0] if ngsp else 0.))*bbb.cmneutdiv*bbb.cmneutdiv_feg \
                * bbb.seg_ue[:, :, 0]

        iig = int(bbb.iigsp) - 1 if nisp > 1 else 0     # the atoms' ion slot (isupgon = 1)
        um = up[ixm1, iyg]                              # up at the cell's west face, per species
        if bbb.isupgon[0] == 1:
            # ion and atom energy sources of the atomic processes (pandf_plasma_energy.m:797-836, residuals :1205-1226,
            # pandf_gas_energy.m calc_gas_energy_residuals); the relative-flow heating seik, w0 seak and its
            # cfnidh2 form seidh, w0 seadh are work terms (not here, see the docstring)
            src["ions' Franck-Condon energy seid"] = bbb.seid.copy()
            seit = bbb.seit
            # ion-atom internal energy: (1 - cftiexclg) in the ions, -1 in the atoms' equation (weight w0)
            src['ion-atom internal energy seit'] = ((1. - cftiexclg) - w[0])*seit
            if w[0]:
                src["atoms' Franck-Condon energy sead"] = w[0]*bbb.sead
            if (bbb.ishymol == 0) and (bbb.cfnidhdis != 0):
                upg = 0.5*(up[:, :, iig] + um[:, :, iig])
                vyc2, v2c2 = self._dis_atom_v2(iig)
                ke = 0.5*bbb.mg[0]*(upg**2 + vyc2 + v2c2)*psordis[:, :, 1]
                # ions lose cftiexclg of it (:1217-1225), the atoms gain cfnidh of it (calc_gas_energy_residuals)
                src['molecular drift heating (ishymol = 0)'] = -cftiexclg*cfn_ei*bbb.cnsor*bbb.cfnidhdis*ke \
                    + w[0]*bbb.cfnidh*bbb.cfnidhdis*ke
        else:
            # ions' energy from the atoms (no inertial atoms), pandf_plasma_energy.m:1228-1239
            upc2 = (bbb.upi[:, :, 0] + bbb.upi[ixm1, iyg, 0])**2
            src['ion kinetic energy of new ions ctsor'] = cfn_ei*bbb.ctsor*1.25e-1*mi[0]*upc2*bbb.fac2sp \
                * psor[:, :, 0]
            src['molecular Franck-Condon ceisor cmesori emolia'] = cfn_ei*bbb.ceisor*bbb.cmesori \
                * (bbb.emolia[:, :, 0] + bbb.emolia[:, :, 1])
            src['cold-atom charge exchange ccoldsor'] = -cfn_ei*bbb.ccoldsor*ng[:, :, 0]*bbb.nucx[:, :, 0] \
                * (1.5*ti - 0.125*mi[0]*upc2 - bbb.eion*ev)*vol

        if ngsp > 0:
            # ion-gas equipartition eqpg (set by calc_gas_energy only with nisp >= 2, used by the residuals always): the ions lose (1 - cftiexclg) of it to the atoms (calc_atom_seic) and all of
            # it to the other gas species (calc_gas_energy), each gas gains it (calc_gas_energy_residuals) with its
            # weight: a net loss to the gas species without an energy equation
            eqpg = bbb.eqpg
            q = zeros((nx+2, ny+2))
            for k in range(ngsp):
                share = (1. - cftiexclg) if k == 0 else 1.
                if w[k] != share:
                    q = q + (w[k] - share)*vol*eqpg[:, :, k]*(ti - tg[:, :, k])
            if ngsp > 1 and bbb.cftgeqp != 0:
                # atom-gas equipartition: +(1 - cftiexclg) X in gas k, -X in the atoms (calc_gas_energy_residuals)
                for k in range(1, ngsp):
                    x = bbb.cftgeqp*vol*bbb.kelighg[k]*ng[:, :, k]*ng[:, :, 0]*(tg[:, :, 0] - tg[:, :, k])
                    q = q + (w[k]*(1. - cftiexclg) - w[0])*x
            src['ion-gas and atom-gas equipartition eqpg, cftgeqp (to gas without an energy equation)'] = q
        if ngsp > com.nhgsp and bbb.cftiimpg != 0:
            # impurity ions to their own gas (engbalg, pandf_gas_energy.m:303-317): -t0 in seic, +t0 in segc
            q = zeros((nx+2, ny+2))
            nucxi, nueli, ni = bbb.nucxi, bbb.nueli, bbb.ni
            ifld_lcs = com.nhsp
            for jz in range(len(com.nzsp)):
                if com.nzsp[jz] <= 0:
                    break
                ifld_fcs = ifld_lcs + 1
                ifld_lcs = ifld_fcs + com.nzsp[jz] - 1
                igz = com.nhgsp + jz          # 0-based gas index of the isotope (Fortran nhgsp + jz + 1)
                if igz >= ngsp:
                    break
                for ifld in range(ifld_fcs - 1, min(ifld_lcs, nisp)):
                    t0 = bbb.cftiimpg*1.5*ni[:, :, ifld]*(nucxi[:, :, ifld] + nueli[:, :, ifld]) \
                        * (ti - tg[:, :, igz])*vol
                    q = q + (w[igz] - 1.)*t0
            src['impurity ions to their gas cftiimpg (to gas without an energy equation)'] = q
        if bbb.ishymol == 1 and ngsp > 1:
            # molecular dissociation (calc_gas_energy, calc_gas_energy_residuals): the fragments' energy
            # eiamoldiss to the ions (all of share 1, cftiexclg of share 2) and the atoms (w0 of share 2); the
            # molecules lose 1.5 tg2 per dissociation (psorg(,,2) < 0)
            eia = bbb.eiamoldiss
            src['molecular dissociation energy eiamoldiss, psorg tg2'] = eia[:, :, 0] \
                + (cftiexclg + w[0])*eia[:, :, 1] + w[1]*bbb.psorg[:, :, 1]*1.5*tg[:, :, 1]
            if bbb.cfnidhdis != 0:
                upg = 0.5*(up[:, :, iig] + um[:, :, iig])
                vyc2, v2c2 = self._dis_atom_v2(iig)
                uuxg, vyg = bbb.uuxg, bbb.vyg
                cm = bbb.cfnidhmol
                if self._dis_facewise():
                    # isgpgyfix = 1, ineudif = 2 (T495): the molecules' squares and the cross products averaged
                    # over the cell's own faces (uuxg on the x faces ixm1, ix, 0 where the code zeroes the face's
                    # flux; vyg on the y faces iy-1, iy), as calc_gas_energy and calc_gas_energy_residuals
                    keep = self._atom_fx_keep()
                    ysh = self._y_south
                    ux2sq = cm*0.5*(keep*uuxg[:, :, 1]**2 + keep[ixm1, iyg]*uuxg[ixm1, iyg, 1]**2)
                    vy2sq = cm*0.5*(vyg[:, :, 1]**2 + ysh(vyg[:, :, 1])**2)
                    cross = cm*0.5*(keep*uuxg[:, :, 1]*uuxg[:, :, 0]
                                    + keep[ixm1, iyg]*uuxg[ixm1, iyg, 1]*uuxg[ixm1, iyg, 0]) \
                        + cm*0.5*(vyg[:, :, 1]*vyg[:, :, 0] + ysh(vyg[:, :, 1]*vyg[:, :, 0]))
                else:
                    ux2sq = ((cm**0.5)*0.5*(uuxg[:, :, 1] + uuxg[ixm1, iyg, 1]))**2
                    vy2sq = ((cm**0.5)*0.5*(vyg[:, :, 1] + vyg[ixm1, iyg, 1]))**2
                    cross = cm*0.25*(uuxg[:, :, 1] + uuxg[ixm1, iyg, 1])*(uuxg[:, :, 0] + uuxg[ixm1, iyg, 0]) \
                        + cm*0.25*(vyg[:, :, 1] + vyg[ixm1, iyg, 1])*(vyg[:, :, 0] + vyg[ixm1, iyg, 0])
                pdi = (1 - bbb.ismolcrm)*psordis[:, :, 1] + bbb.ismolcrm*psordis[:, :, 0]
                mg0 = bbb.mg[0]
                ions = -cftiexclg*cfn_ei*bbb.cnsor*bbb.cfnidhdis*0.5*mg0*(upg**2 + vyc2 + v2c2)*pdi \
                    - cftiexclg*bbb.cfnidhdis*0.5*mg0*(ux2sq + vy2sq)*pdi + cftiexclg*bbb.cfnidhdis*mg0*cross*pdi
                atoms = -bbb.cfnidh*bbb.cfnidhdis*0.5*mg0*(upg**2 + vyc2 + v2c2)*psordis[:, :, 1] \
                    - bbb.cfnidhdis*0.5*mg0*(ux2sq + vy2sq)*psordis[:, :, 1] \
                    + bbb.cfnidhdis*mg0*cross*psordis[:, :, 1]
                src['molecular drift heating (ishymol = 1)'] = ions + w[0]*atoms

        self.engsrc_c = {k: where(cell, v, 0.) for k, v in src.items()}

        # ---------------------------------------------------------------------------------------------------
        # The corrected error, and each correction against engbal's engerr
        # ---------------------------------------------------------------------------------------------------
        pabs = abs(pwrin)
        inflow_c = inflow(self.fetx_c, self.fety_c)
        self.engerr_c = (inflow_c + sum(self.engsrc_c.values()))/pabs
        self.engerr_c_tot = self.engerr_c[cell].sum()

        # engbal's sinks, without its ishosor averaging (prad as it is now)
        ps = bbb.psor[:, :, 0]
        pmloss = (1-bbb.ismolcrm)*bbb.cnsor*(bbb.ediss*ev*(0.5*psordis[:, :, 1]) + bbb.ceisor*bbb.eion*ev
                                             * psordis[:, :, 1]) \
            + bbb.ismolcrm*bbb.cnsor*(bbb.cmesori*(bbb.emolia[:, :, 0] + bbb.emolia[:, :, 1])
                                      + bbb.cmesore*bbb.edisse)
        peirad = bbb.cnsor*(bbb.erliz + bbb.erlrc + bbb.ebind*ev*ps - bbb.ebind*ev*psorrg[:, :, 0] + pmloss)
        sinks = peirad          # engbal also added png2ni, which nothing set (removed, T464-18 step 7)
        if bbb.isimpon != 0:
            sinks = sinks + bbb.prad*vol
        corr = {}
        corr['fluxfacy on y flows'] = inflow(zero, (fluxfacy - 1.)*fy_eb)
        corr['phi J flow'] = inflow(em_x, fluxfacy*em_y)
        corr['gas energy flows'] = inflow(*flows['gas'])
        corr['plate viscous flow'] = inflow(vis_x - part['viscous'][0] + fmx - part['fmixy'][0], zero)
        corr['radial viscous flow'] = inflow(zero, fluxfacy*(vis_y - part['viscous'][1]))
        corr["sinks: engbal's removed"] = where(cell, sinks, 0.)
        for k, v in self.engsrc_c.items():
            corr['source: ' + k] = v
        self.engcorr = {k: v/pabs for k, v in corr.items()}
        self.engcorr_tot = {k: v[cell].sum() for k, v in self.engcorr.items()}


    @staticmethod
    def _fmiy_viscous():
        """ the viscous part of the momentum equations' radial flux fmiy on the faces (ix, iy+1/2), iy = 0..ny,
        shape (nx+2, ny+1, nusp): fd2tra's diffusive term -cony (py1 - py0) at zero flow (pos = 1; py0, py1 the
        face values: up, or with isnonog = 1 the weights fxm.. (methy 7, 8: fxmv..; methy 6 of log up); 0 with
        methy = 1, which has no diffusive term), zeroed at
        the X-point faces with isnfmiy = 1 as up_xp_xpt. The same as fmiy with cmfx = cmfy = 0 when the diffusive
        term does not depend on the flow (methu's y digit 4, 5 or cfupwsm > 0 make it depend). """
        from uedge import bbb, com
        from numpy import zeros, arange, exp, log, errstate

        nx, ny, nxpt = com.nx, com.ny, com.nxpt
        ixm1, ixp1, up, cony = bbb.ixm1, bbb.ixp1, bbb.up, bbb.cony
        Jf = slice(0, ny+1)
        iyf = arange(0, ny+1)[None, :]
        methy = abs(bbb.methu)//10
        out = zeros((nx+2, ny+1, com.nusp))
        if com.isnonog == 1:
            # fd2tra's face values: the velocity-cell weights fxmv.. for methy 7, 8, the density-cell weights
            # fxm.. otherwise
            if methy in (7, 8):
                fxm, fx0, fxp, fxmy, fxpy = com.fxmv, com.fx0v, com.fxpv, com.fxmyv, com.fxpyv
            else:
                fxm, fx0, fxp, fxmy, fxpy = com.fxm, com.fx0, com.fxp, com.fxmy, com.fxpy
            m0, p0 = ixm1[:, Jf], ixp1[:, Jf]                   # neighbours in row iy
            m1, p1 = ixm1[:, 1:ny+2], ixp1[:, 1:ny+2]            # neighbours in row iy+1
        for f in range(com.nusp):
            u = up[:, :, f]
            if com.isnonog == 1:
                with errstate(invalid='ignore', divide='ignore'):
                    v = log(u) if methy == 6 else u
                py0 = fxm[:, Jf, 0]*v[m0, iyf] + fx0[:, Jf, 0]*v[:, Jf] + fxp[:, Jf, 0]*v[p0, iyf] \
                    + fxmy[:, Jf, 0]*v[m1, iyf+1] + fxpy[:, Jf, 0]*v[p1, iyf+1]
                py1 = fxm[:, Jf, 1]*v[m1, iyf+1] + fx0[:, Jf, 1]*v[:, 1:ny+2] + fxp[:, Jf, 1]*v[p1, iyf+1] \
                    + fxmy[:, Jf, 1]*v[m0, iyf] + fxpy[:, Jf, 1]*v[p0, iyf]
                if methy == 6:
                    py0, py1 = exp(py0), exp(py1)
            else:
                py0, py1 = u[:, Jf], u[:, 1:ny+2]
            if methy == 1:                          # fd2tra's methy 1: upwind flow only, no diffusive term
                continue
            out[:, :, f] = -cony[:, Jf, f]*(py1 - py0)
            if bbb.isnfmiy == 1:                    # up_xp_xpt zeroes fmiy at the X-point faces
                for k in range(nxpt):
                    k2 = nxpt - 1 if k == 0 else k - 1
                    for ixk, iyk in ((com.ixpt1[k], com.iysptrx1[k]), (com.ixpt2[k2], com.iysptrx2[k2])):
                        if 0 <= iyk <= ny:
                            out[ixk, iyk, f] = 0.
        return out


    @staticmethod
    def _dis_facewise():
        """ True where the molecular dissociation drift heating takes the face-wise form (isgpgyfix = 1 and
        ineudif = 2, YOLO T495; bbb/pandf_gas_energy.m, pandf_plasma_energy.m) """
        from uedge import bbb
        return int(getattr(bbb, "isgpgyfix", 0)) == 1 and int(bbb.ineudif) == 2

    @staticmethod
    def _y_south(a):
        """ a(ix, iy-1) on the (nx+2, ny+2) grid (row 0 gets 0): the south face of cell (ix, iy) """
        from numpy import zeros_like
        out = zeros_like(a)
        out[:, 1:] = a[:, :-1]
        return out

    @staticmethod
    def _atom_fx_keep():
        """ atom_fx_zero of bbb/geometry.m as a (nx+2, ny+2) weight: 0. on the x faces whose particle flux the code
        zeroes after the flux kernels (the symmetry plane nxc-1..nxc+1 with isudsym = 1 or dnXtarget, the limiter
        face ix_lim at iy >= iy_lims, the double-null split face ixrb(1)+1), 1. elsewhere (T495) """
        from uedge import bbb, com
        from numpy import ones
        keep = ones((com.nx+2, com.ny+2))
        g = com.geometry
        if not isinstance(g, (bytes, str)):
            g = g[0] if len(g) else b""
        g = (g.decode() if isinstance(g, bytes) else str(g)).strip()
        if (com.isudsym == 1 or g == "dnXtarget") and com.nxc > 1:
            keep[com.nxc-1:com.nxc+2, :] = 0.
        if com.islimon != 0 and 0 <= com.ix_lim <= com.nx+1:
            keep[com.ix_lim, max(0, com.iy_lims):] = 0.
        if com.nxpt == 2 and bbb.ixmxbcl == 1:
            keep[com.ixrb[0]+1, :] = 0.
        return keep

    def _dis_atom_v2(self, iig):
        """ The atoms' squared cross-field speeds of the molecular dissociation drift heating, (vycc**2, v2cc**2)
        of the code: with isgpgyfix = 1 and ineudif = 2 (T495) the mean over the cell's own faces of the squares
        (vy on the y faces iy-1, iy; v2 on the x faces ixm1, ix, 0 where the code zeroes the face's flux), else the
        square of the mean of the faces ix and ixm1 (vy: their north faces) """
        from uedge import bbb, com
        ixm1 = bbb.ixm1
        iyg = self._iy_grid()
        vy, v2 = bbb.vy[:, :, iig], bbb.v2[:, :, iig]
        if self._dis_facewise():
            keep = self._atom_fx_keep()
            vyc2 = bbb.cfnidhgy*0.5*(vy**2 + self._y_south(vy)**2)
            v2c2 = bbb.cfnidhg2*0.5*(keep*v2**2 + keep[ixm1, iyg]*v2[ixm1, iyg]**2)
        else:
            vyc2 = ((bbb.cfnidhgy**0.5)*0.5*(vy + vy[ixm1, iyg]))**2
            v2c2 = ((bbb.cfnidhg2**0.5)*0.5*(v2 + v2[ixm1, iyg]))**2
        return vyc2, v2c2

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
        """ Port of the Fortran pradpltwl (bbb/oderhs.m, removed at T464-18 step 7): the radiation power flux on the divertor plates, the outer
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
        from numpy import zeros, arctan2, minimum, array_equal, concatenate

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
            if array_equal(r1[1:], r2[:-1]) and array_equal(z1[1:], z2[:-1]):
                # neighbouring elements share a corner (all registry grids): one arctan2 per corner, the same
                # values as one per element end
                rc, zc = concatenate((r1, r2[-1:])), concatenate((z1, z2[-1:]))
                theta = arctan2(zc[:, None, None] - zs, rc[:, None, None] - rs)
                theta_ray1, theta_ray2 = theta[:-1], theta[1:]
            else:
                theta_ray1 = arctan2(z1[:, None, None] - zs, r1[:, None, None] - rs)
                theta_ray2 = arctan2(z2[:, None, None] - zs, r2[:, None, None] - rs)
            dtheta = abs(theta_ray1 - theta_ray2)
            return minimum(dtheta, 2*pi - dtheta)/(2*pi)

        def flux(frth, area):
            """ (h, z) power flux on each viewing element of the given areas """
            frth = frth.reshape(frth.shape[0], -1)     # (element, source cell)
            return (frth @ hydrogen.ravel())/area, (frth @ impurity.ravel())/area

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
        """ Port of the Fortran plateflux (bbb/oderhs.m, removed at T464-18 step 7): particle and power fluxes to the divertor plates of each mesh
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
        from numpy import zeros, arange, where

        ny, nxpt, nfsp = com.ny, com.nxpt, com.nfsp
        ev, mi, zi = bbb.ev, bbb.mi, bbb.zi
        fnix, up, upi = bbb.fnix, bbb.up, bbb.upi

        # Particle flux and mean ion energy
        for var in ['gdilb', 'gdirb', 'engilb', 'engirb']:
            self.__dict__[var] = zeros((ny+2, com.nisp, nxpt))
        plates = []                                     # per mesh region: ixi, ixo, plate rows iy, sxi, sxo
        for jx in range(nxpt):
            ixi, ixo = com.ixlb[jx], com.ixrb[jx]
            iy = arange(1, ny+2)
            iy = iy[~self._closed_face(ixo, iy)]       # a closed core row has no plate: 0
            sxo = com.sx[ixo, iy]/com.cosangfx[ixo, iy]
            sxi = com.sx[ixi, iy]/com.cosangfx[ixi, iy]
            plates.append((ixi, ixo, iy, sxi, sxo))
            sp = slice(0, nfsp)                         # all species at once: (rows, species)
            self.gdilb[iy, sp, jx] = -fnix[ixi, iy, sp]/sxi[:, None]
            self.gdirb[iy, sp, jx] = fnix[ixo, iy, sp]/sxo[:, None]
            self.engilb[iy, sp, jx] = (2.*bbb.ti[ixi, iy]/ev)[:, None] \
                + zi[None, sp]*(bbb.phi[ixi, iy] - bbb.phi0l[iy, jx])[:, None]
            self.engirb[iy, sp, jx] = (2.*bbb.ti[ixo+1, iy]/ev)[:, None] \
                + zi[None, sp]*(bbb.phi[ixo+1, iy] - bbb.phi0r[iy, jx])[:, None]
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
        charged = zi[:nfsp] > 0
        nusp = com.nusp
        for jx in range(nxpt):
            ixi, ixo, iy, sxi, sxo = plates[jx]
            # Kinetic power of every species (rows, species): upi = 0 for neutral species, up instead
            sp = slice(0, nfsp)
            uo = where(charged[None, :], upi[ixo, iy, sp], up[ixo, iy, sp])
            ui = where(charged[None, :], upi[ixi, iy, sp], up[ixi, iy, sp])
            kino = (0.5*mi[None, sp]*uo**2*fnix[ixo, iy, sp])/sxo[:, None]
            kini = (-0.5*mi[None, sp]*ui**2*fnix[ixi, iy, sp])/sxi[:, None]
            # Viscous power of the nusp momentum species; up of a neutral species is not 0
            su = slice(0, nusp)
            tempvo = -bbb.ckinfl*0.5*com.sx[ixo, iy][:, None]*bbb.visx[ixo, iy, su]*com.gx[ixo, iy][:, None] \
                * (up[ixo, iy, su]**2 - up[ixo-1, iy, su]**2)/sxo[:, None]
            tempvi = bbb.ckinfl*0.5*com.sx[ixi, iy][:, None]*bbb.visx[ixi+1, iy, su]*com.gx[ixi+1, iy][:, None] \
                * (up[ixi+1, iy, su]**2 - up[ixi, iy, su]**2)/sxi[:, None]
            self.sdirbd[iy, sp, jx] = kino
            self.sdilbd[iy, sp, jx] = kini
            self.sdirbd[iy, su, jx] += tempvo
            self.sdilbd[iy, su, jx] += tempvi
            # Species sums in the Fortran's order: the kinetic parts, then the viscous ones
            sdirb = zeros(iy.shape)
            sdilb = zeros(iy.shape)
            for id in range(nfsp):
                sdirb = sdirb + kino[:, id]
                sdilb = sdilb + kini[:, id]
            for id in range(nusp):
                sdirb = sdirb + tempvo[:, id]
                sdilb = sdilb + tempvi[:, id]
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


    def wallflux(self):
        """ Port of the Fortran wallflux (bbb/oderhs.m, removed at T464-18 step 7): particle and power fluxes to the outer wall (the radial face
        iy = ny), set for ix = 1..nx and then the Fortran's corner copies, and the radiation flux on the
        private-flux walls. Calls pradpltwl.

        gwalli (nx+2, nisp) [1/m^2 s]      ion particle flux, species 0..nfsp-1
        engwalli (nx+2, nisp) [V]          mean ion energy 2 ti/ev + zi phi at iy = ny+1
        swalli (nx+2,) [W/m^2]             ion power flux: radial kinetic + feiy
        swalle (nx+2,) [W/m^2]             electron power flux: feey + fqy phi
        swbind (nx+2,) [W/m^2]             binding energy flux of the hydrogen ions
        swallr (nx+2,) [W/m^2]             radiation power flux, pwr_wallh + pwr_wallz
        swallt (nx+2,) [W/m^2]             swalle + swalli + swbind + swallr
        spfwallr (nx+2, nxpt) [W/m^2]      private-flux wall radiation, pwr_pfwallz + pwr_pfwallh
        Also kept: swallid (nx+2, nfsp), the per-species kinetic part of swalli (a Fortran local).
        """
        from uedge import bbb, com
        from numpy import zeros, where

        nx, ny, nfsp = com.nx, com.ny, com.nfsp
        ev = bbb.ev
        ix = slice(1, nx+1)
        sy = com.sy[ix, ny]

        # Particle flux and mean ion energy
        sp = slice(0, nfsp)                             # all species at once: (ix, species)
        self.gwalli = zeros((nx+2, com.nisp))
        self.engwalli = zeros((nx+2, com.nisp))
        self.gwalli[ix, sp] = bbb.fniy[ix, ny, sp]/sy[:, None]
        self.engwalli[ix, sp] = (2.*bbb.ti[ix, ny+1]/ev)[:, None] + bbb.zi[None, sp]*bbb.phi[ix, ny+1][:, None]

        # Radiation, ion, electron and binding power fluxes
        self.pradpltwl()
        self.swallr = self.pwr_wallh + self.pwr_wallz
        self.spfwallr = self.pwr_pfwallz + self.pwr_pfwallh
        self.swallid = zeros((nx+2, nfsp))
        self.swalli = zeros(nx+2)
        u = where((bbb.zi[:nfsp] > 0)[None, :], bbb.upi[ix, ny, sp], bbb.up[ix, ny, sp])   # upi = 0 for neutrals
        self.swallid[ix] = (0.5*bbb.mi[None, sp]*u**2*bbb.fniy[ix, ny, sp])/sy[:, None]
        for id in range(nfsp):                          # the Fortran's order of the species sum
            self.swalli[ix] = self.swalli[ix] + self.swallid[ix, id]
        self.swalli[ix] = self.swalli[ix] + bbb.feiy[ix, ny]/sy
        self.swbind = zeros(nx+2)
        self.swbind[ix] = bbb.fniy[ix, ny, 0]*bbb.ebind*ev/sy
        self.swalle = zeros(nx+2)
        self.swalle[ix] = (bbb.feey[ix, ny] + bbb.fqy[ix, ny]*bbb.phi[ix, ny+1])/sy
        self.swallt = zeros(nx+2)
        self.swallt[ix] = self.swalle[ix] + self.swalli[ix] + self.swbind[ix] + self.swallr[ix]

        # Corner values
        for var in ['gwalli', 'engwalli', 'swallr', 'swalli', 'swalle', 'swbind', 'swallt']:
            self.__dict__[var][0] = self.__dict__[var][1]
            self.__dict__[var][nx+1] = self.__dict__[var][nx]


    def outwallflux(self):
        """ Port of the Fortran outwallflux (bbb/pandf_boundary.m), which bbb.exmain() called after each step when
        bbb.isoutwall = 1 until T464-18 step 7 (export_outwallflux below replaces that call): the fluxes for a wall
        code (WallPSI): particle flux, heat flux, mean energy
        (heat flux / particle flux; inf or nan where the particle flux is 0, as in the Fortran) and potential
        energy of the hydrogen ions (h2p1, species 0), the electrons (e) and the atoms of gas 0 (h2, the thermal
        flux n vth/4), on the plates, the outer wall and the private-flux walls. Named and shaped as the
        Fortran's Outpwall arrays:

        ue_<quantity>lb, ue_<quantity>rb (ny+2, nxptmx)   left (face ixlb) and right (face ixrb, guard ixrb+1)
                                                          plate of each mesh region, iy = 1..ny
        ue_<quantity>yo (nx+2,)                           outer wall (face iy = ny, guard ny+1), ix = 1..nx
        ue_<quantity>yi (nx+2,)                           private-flux walls (face iy = 0), ix = ixlb+1..ixpt1
                                                          and ixpt2+1..ixrb of each mesh region
        quantity: part_flux [1/m^2 s], heat_flux [W/m^2], mean_eng [J], pot_eng [J]; species h2p1, e, h2
        (pot_eng for h2p1 only). The plate fluxes are per unit area of the tilted plate face, sxnp = sx/cosangfx,
        as plateflux (they used sx*cosangfx before 2026-12-23: 1/cosangfx**2 too large).
        """
        from uedge import bbb, com
        from numpy import zeros, sqrt, arange, errstate

        nx, ny = com.nx, com.ny
        nxptmx = bbb.csfaclb.shape[1]       # the bbb.v parameter nxptmx (csfaclb is (nispmx, nxptmx))
        pi, qe, ebind = bbb.pi, bbb.qe, bbb.ebind
        fnix, fniy, fqx, fqy = bbb.fnix, bbb.fniy, bbb.fqx, bbb.fqy
        feix, feex, feiy, feey = bbb.feix, bbb.feex, bbb.feiy, bbb.feey
        ng, tg, te = bbb.ng, bbb.tg, bbb.te
        mi0, mg0 = bbb.mi[0], bbb.mg[0]
        sxnp, sy = com.sxnp, com.sy
        out = {}                            # 'ue_<quantity><species><side>': array
        for side, shape in (('lb', (ny+2, nxptmx)), ('rb', (ny+2, nxptmx)), ('yi', nx+2), ('yo', nx+2)):
            for name in ('part_fluxh2p1', 'part_fluxe', 'part_fluxh2', 'heat_fluxh2p1', 'heat_fluxe',
                         'heat_fluxh2', 'mean_engh2p1', 'mean_enge', 'mean_engh2', 'pot_engh2p1'):
                out['ue_' + name + side] = zeros(shape)

        def thermal(ix, iy):
            """ the one-way thermal particle flux n vth/4 of gas 0 """
            return 0.25*sqrt(8*tg[ix, iy, 0]/(pi*mg0))*ng[ix, iy, 0]

        def store(side, at, part_i, part_e, part_g, heat_i, heat_e, heat_g, pot_i):
            """ the side's fluxes at the elements at, and the mean energies heat flux / particle flux (inf or nan
            where the particle flux is 0) """
            for name, a in (('part_fluxh2p1', part_i), ('part_fluxe', part_e), ('part_fluxh2', part_g),
                            ('heat_fluxh2p1', heat_i), ('heat_fluxe', heat_e), ('heat_fluxh2', heat_g),
                            ('mean_engh2p1', heat_i/part_i), ('mean_enge', heat_e/part_e),
                            ('mean_engh2', heat_g/part_g), ('pot_engh2p1', pot_i)):
                out['ue_' + name + side][at] = a

        iy = arange(1, ny+1)
        with errstate(divide='ignore', invalid='ignore'):
            for jx in range(com.nxpt):
                at = (iy, jx)
                # Left plate (inner divertor): the outward direction is -x
                ix = com.ixlb[jx]
                sxpl = sxnp[ix, iy]     # the tilted plate face's area sx/cosangfx, as plateflux
                part_i = -fnix[ix, iy, 0]/sxpl
                # fqx is the current in +x; the outward electron flux is -fnix/A + fqx/(qe A) (T452)
                part_e = -fnix[ix, iy, 0]/sxpl + fqx[ix, iy]/qe/sxpl
                part_g = thermal(ix, iy)
                kap, tep = bbb.kappal[iy, jx], te[ix, iy]
                store('lb', at, part_i, part_e, part_g,
                      -(feix[ix, iy] + 0.5*mi0*bbb.up[ix, iy, 0]**2*fnix[ix, iy, 0])/sxpl + part_e*kap*tep,
                      -feex[ix, iy]/sxpl - part_e*kap*tep, tg[ix, iy, 0]*part_g, ebind*part_i)

                # Right plate (outer divertor): face ixrb, guard cell ixrb+1
                ix, ixg = com.ixrb[jx], com.ixrb[jx] + 1
                sxpl = sxnp[ix, iy]
                part_i = fnix[ix, iy, 0]/sxpl
                part_e = fnix[ix, iy, 0]/sxpl - fqx[ix, iy]/qe/sxpl
                part_g = thermal(ixg, iy)
                kap, tep = bbb.kappar[iy, jx], te[ixg, iy]
                store('rb', at, part_i, part_e, part_g,
                      (feix[ix, iy] + 0.5*mi0*bbb.up[ix, iy, 0]**2*fnix[ix, iy, 0])/sxpl + part_e*kap*tep,
                      feex[ix, iy]/sxpl - part_e*kap*tep, tg[ixg, iy, 0]*part_g, ebind*part_i)

            # Outer wall: face iy = ny, guard row ny+1
            ix = arange(1, nx+1)
            syu = sy[ix, ny]
            part_i = fniy[ix, ny, 0]/syu
            part_e = fniy[ix, ny, 0]/syu - (fqy[ix, ny]/qe)/syu
            part_g = thermal(ix, ny+1)
            store('yo', ix, part_i, part_e, part_g, feiy[ix, ny]/syu + part_e*3.0*te[ix, ny+1],
                  feey[ix, ny]/syu - part_e*3.0*te[ix, ny+1], tg[ix, ny+1, 0]*part_g, ebind*part_i)

            # Private-flux walls: face iy = 0 of the leg faces of each mesh region; the outward direction is -y
            for jx in range(com.nxpt):
                for ixs, ixe in [(com.ixlb[jx]+1, com.ixpt1[jx]), (com.ixpt2[jx]+1, com.ixrb[jx])]:
                    ix = arange(ixs, ixe+1)
                    syu = sy[ix, 0]
                    part_i = -fniy[ix, 0, 0]/syu
                    part_e = -fniy[ix, 0, 0]/syu + (fqy[ix, 0]/qe)/syu
                    part_g = thermal(ix, 0)
                    store('yi', ix, part_i, part_e, part_g, -feiy[ix, 0]/syu + part_e*3.0*te[ix, 0],
                          -feey[ix, 0]/syu - part_e*3.0*te[ix, 0], tg[ix, 0, 0]*part_g, -ebind*part_i)
        self.__dict__.update(out)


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
            # One engbal per state: with ishosor = 1 each engbal averages prad and pradz again
            self.balance_power()
            self.balance_particles(redo=False)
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


    def compare_fortran(self, routines=None, pwrin=1.0, reference=None):
        """ Compares each port with the Fortran diagnostic it replaces at the current state, and returns
        {routine: {array: difference}} (see difference()).

        The Fortran routines (bbb.engbal, pradpltwl, plateflux, wallflux and the exmain call of outwallflux) were
        removed after the ports were checked (T464-18 step 7). On a build that still has a routine it is run (for
        outwallflux: its reference is the ue_* arrays as the last bbb.exmain() with bbb.isoutwall = 1 left them,
        so compare it before anything evaluates pandf again); otherwise reference must hold its frozen outputs,
        {routine: {array: ndarray}}, taken from such a build at the same state (tools/yolo/balcheck.py keeps
        them). A routine in reference is compared against it even when the build has the routine. The references
        used are kept in self.fortran_reference.

        engbal with bbb.ishosor = 1 overwrites bbb.prad and bbb.pradz with volume averages: they are put back
        before the port runs (which overwrites them again), and both results are compared as 'prad', 'pradz'.
        The default routines (routines=None) leave outwallflux out unless bbb.isoutwall = 1.
        """
        from uedge import bbb
        from numpy import array

        if routines is None:
            # Without isoutwall = 1 the ue_* arrays are no reference for outwallflux
            routines = [name for name in self.FORTRAN_OUTPUTS
                        if (name != 'outwallflux') or (bbb.isoutwall == 1)]
        reference = reference or {}
        self.fortran_reference = {}
        result = {}
        for name in routines:
            outputs = list(self.FORTRAN_OUTPUTS[name])
            overwritten = []
            if (name == 'engbal') and (bbb.ishosor == 1):
                overwritten = ['prad', 'pradz', 'psor_tmpov']
            result[name] = {}
            if name in reference:
                ref = {var: reference[name].get(var) for var in outputs + overwritten}
            elif self.has_fortran(name):
                before = {var: array(getattr(bbb, var)).copy() for var in overwritten}
                if name == 'engbal':
                    bbb.engbal(pwrin)
                elif name != 'outwallflux':
                    getattr(bbb, name)()
                ref = {var: self._fortran_value(var) for var in outputs + overwritten}
                for var in overwritten:
                    getattr(bbb, var)[...] = before[var]
            else:
                result[name]['(Fortran)'] = {'error': 'this build has no Fortran ' + name
                                             + ' (removed, T464-18 step 7): pass its frozen reference'}
                continue
            self.fortran_reference[name] = ref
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
                if ref[var] is None:
                    if array(port).size == 0:
                        result[name][var] = self.difference(port, port)
                    else:
                        result[name][var] = {'error': 'Fortran array unallocated'}
                    continue
                result[name][var] = self.difference(port, ref[var])
        return result


    @staticmethod
    def has_fortran(name):
        """ Whether this build still has the Fortran diagnostic name (all were removed at T464-18 step 7). The
        Fortran outwallflux was never Python-callable: it is looked up as the symbol outwallflux_ of the bbb
        library, which bbb.exmain() called with bbb.isoutwall = 1. """
        from uedge import bbb
        if name != 'outwallflux':
            return hasattr(bbb, name)
        import ctypes
        import uedge.bbbpy as bbbpy
        return hasattr(ctypes.CDLL(bbbpy.__file__), 'outwallflux_')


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


def export_outwallflux(evaluate=True):
    """ The isoutwall = 1 export of the wall fluxes to a wall code (WallPSI). Until T464-18 step 7 bbb.exmain()
    called the Fortran outwallflux after each step when bbb.isoutwall = 1; a bare exmain no longer exports. The
    run helpers call this function after convergence when bbb.isoutwall = 1 (UeRun.converge and rundt on SUCCESS,
    UeRun.continuation_solve when it reaches the target); a script that runs exmain itself calls it.

    It runs UeBalance().outwallflux() at the current state and writes each ue_* array into the Forthon array of
    the same name (bbb.ue_*, group Outpwall, allocated by bbb.allocate()), where a wall code and existing scripts
    read them, and returns the UeBalance, whose ue_* attributes hold the same values. With evaluate=True (the
    default) it first evaluates pandf(-1, -1) at bbb.yl, so the fluxes belong to that state (the Fortran call used
    whatever the solver's last evaluation left). """
    from uedge import bbb
    if evaluate:
        bbb.pandf(-1, -1, bbb.neq, 1., bbb.yl, bbb.yldot)
    bal = UeBalance()
    bal.outwallflux()
    for name in UeBalance.FORTRAN_OUTPUTS['outwallflux']:
        getattr(bbb, name)[...] = getattr(bal, name)
    return bal


def checkbal(routines=None, pwrin=1.0, reference=None):
    """ Compares the UeBalance ports with the Fortran diagnostics they replace at the current state and prints the
    largest difference of every output array (UeBalance.compare_fortran). Returns the comparison. The Fortran
    routines were removed (T464-18 step 7): on a build without them, reference holds their frozen outputs
    ({routine: {array: ndarray}}, tools/yolo/balcheck.py). By default outwallflux is compared only with
    bbb.isoutwall = 1: on a build that still has it, its Fortran reference is the ue_* arrays that the last exmain
    with isoutwall = 1 left, so an exmain must have run since the state was set. """
    bal = UeBalance()
    result = bal.compare_fortran(routines=routines, pwrin=pwrin, reference=reference)
    bal.print_comparison(result)
    return result
