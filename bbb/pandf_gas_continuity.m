c!include "bbb.h"
c!include "../com/com.h"
c!include "../mppl.h"
c!include "../sptodp.h"



c ======================================================================
c  Here we do the neutral gas diffusion model, if isngon=1.
c  The diffusion is flux limited using the thermal flux.
c
c  If we are solving for the neutral parallel momentum (isupgon=1)
c  we only want the perpendicular flux of neutrals
c  and the corresponding perp velocity.
c  Franck-Condon neutrals complicate the picture with parallel momentum.
c  Not yet resolved in the coding.
c
c  Stage 15 (T481 C6; interface-layer.md § 4.3): the diffusive gas
c  transport. ineudif selects one of four models, each a dispatch below
c  of the kernels further down (ng_cf_x_<v>, ng_cf_y_<v>, fd2tra, the
c  non-orthogonal flux and the limits, the velocities), called per gas
c  species in today's order on today's ranges: neudif (ineudif = 1, v =
c  n), neudifpg (2, pg), neudifl (3, log), neudifo (else, old).
c ======================================================================
c STAGE 15 OUT conxg,floxg,conyg,floyg,vygtan,fngx,fngy,fngxy,flngx,flngy,flngxy,fngx4ord,fngy4ord,uug,uuxg,vyg,vy,uu,v2 IN ng,tg,logtg,logng,lng,pg,logpg,ngy0,ngy1,pgy0,pgy1,nuix,nuiz,uu,up,vy
c
      subroutine neudif
c     ineudif = 1: the gas density ng is differenced
      implicit none
      integer methgx, methgy, igsp, ix, iy, ix1
      real tnuiz, ngnot, lmfp
      Use(Dim)      # nx,ny,ngsp,nxpt
      Use(Xpoint_indices)      # ixrb
      Use(Share)    # geometry,nxc,isnonog,islimon,ix_lim,iy_lims
      Use(UEpar)    # methg,isupgon,ishymol,is1D_gbx,ixgb,pcolwid,agdc,nurlxg,ngbackg
      Use(Coefeq)   # cngsor
      Use(Rccoef)   # recycp
      Use(Selec)    # i1,i2,i4,i5,i6,i8,j1,j2,j4,j5,j6,j8,ixm1
      Use(Comgeo)   # vol, gx, sx
      Use(Compla)   # mi, ng, tg, logtg, logng, ngy0, ngy1, uu, up, vy, vygtan, uug, vyg
      Use(Comflo)   # fngx,fngy,fngxy,fnix
      Use(Conduc)   # nuiz, nucx, nuix
      Use(Rhsides)  # resng,psorg,psorcxg,psorrg,psordis
      Use(Comtra)   # fluxfacy
      Use(Locflux)  # floxg,floyg,conxg,conyg
      Use(Volsrc)   # volpsorg,psgov_use

c ------------------
      methgx = mod(methg, 10)
      methgy = methg/10

      do igsp = 1, ngsp

c.... The x and y face coefficients
      call ng_cf_x_n(i1, i5, j4, j8, igsp, methgx, ng, tg, logtg, nuix,
     .               nuiz, uu, up, vygtan, conxg, floxg)
      call ng_cf_y_n(i4, i8, j1, j5, igsp, methgy, tg, logtg, ngy0,
     .               ngy1, nuix, nuiz, vy, conyg, floyg)

*  --------------------------------------------------------------------
*  compute the neutral particle flow
*  --------------------------------------------------------------------

      call fd2tra (nx,ny,floxg,floyg,conxg,conyg,
     .             ng(0:nx+1,0:ny+1,igsp),fngx(0:nx+1,0:ny+1,igsp),
     .             fngy(0:nx+1,0:ny+1,igsp),0,methg)

c...  Addition for nonorthogonal mesh
      if (isnonog .eq. 1) then
         call ng_fx_nonog_n(i1, min(i6, nx), j1, min(j6, ny), igsp,
     .                      methgx, ng, logng, tg, nuix, nuiz, fngxy)
c...  Fix the total fluxes; note the loop indices same as fd2tra
         call ng_fx_lim(i1, i5, j4, j8, igsp, ng, tg, fngxy, fngx)
c ...   adjust y-fluxes to prevent pumpout
         call ng_fy_lim(i4, i8, j1, j5, igsp, ng, tg, ngy0, ngy1, fngy)
      endif
c...  Finished with nonorthogonal mesh part

c ... The neutral flow velocities; the inertial atoms' uu
      call ng_cf_vel_n(i1, i5, j1, j5, igsp, ng, up, fngx, fngy, uug,
     .                 vyg, vy)
c **- loop for uu just as in the previous version - needed for correct Jac?
      if (isupgon(igsp) .eq. 1) call ng_cf_uu_n(i1, i6, j4, j6, igsp,
     .                                           uug, uu)

c.... Calculate the residual for the gas equation for diffusive neutral case

      if (isupgon(igsp).eq.0) then
         do iy = j2, j5
	      if ((isudsym==1.or.geometry.eq.'dnXtarget') .and. nxc > 1) then
	      fngx(nxc-1,iy,igsp) = 0.
	      fngx(nxc,  iy,igsp) = 0.
	      fngx(nxc+1,iy,igsp) = 0.
	    endif
            if (islimon.ne.0.and.iy.ge.iy_lims) fngx(ix_lim,iy,igsp)=0.
            if (nxpt==2) fngx(ixrb(1)+1,iy,igsp)=0.
       	    do ix = i2, i5
               ix1 = ixm1(ix,iy)
               resng(ix,iy,igsp) = cngsor * (psorg(ix,iy,igsp) +
     .                         psorcxg(ix,iy,igsp) + psorrg(ix,iy,igsp))
     .                       + volpsorg(ix,iy,igsp)                    
     .                       - fngx(ix,iy,igsp) + fngx(ix1,iy  ,igsp)
     .             - fluxfacy*(fngy(ix,iy,igsp) - fngy(ix ,iy-1,igsp))
     .                       + psgov_use(ix,iy,igsp)*vol(ix,iy)
               if (igsp.eq.1 .and. ishymol.eq.1) resng(ix,iy,igsp) =
     .                  resng(ix,iy,igsp)+psordis(ix,iy,2)
            end do
        end do
      endif

       end do   # end of igsp loop from the beginning of subroutine

c...  Special coding for the 1-D gas-box model
      if (is1D_gbx.eq.1) then
         tnuiz = 0.
         do ix = 0, ixgb-1
	    lmfp = sqrt(2*tg(ix,1,1)/(mi(1)*nuiz(ix,1,1)*nucx(ix,1,1)))
            tnuiz = tnuiz + exp(-pcolwid/lmfp + agdc*(ix-ixgb))*
     .                                         nuiz(ix,1,1)/gx(ix,1)
         enddo        
         do ix = ixgb, nx+1
	    lmfp = sqrt(2*tg(ix,1,1)/(mi(1)*nuiz(ix,1,1)*nucx(ix,1,1)))
            tnuiz = tnuiz + exp(-pcolwid/lmfp)*nuiz(ix,1,1)/gx(ix,1)
         enddo
         ngnot = max( recycp(1)*fnix(nx,1,1)/(sx(nx,1)*tnuiz),
     .                                                    ngbackg(1) )
         if (i5+1 .gt. ixgb) then  # In gas-box region; i5+1 to be safe
            do ix = ixgb, nx+1
	       lmfp = sqrt(2*tg(ix,1,1)/(mi(1)*nuiz(ix,1,1)*nucx(ix,1,1)))
               resng(ix,1,1) = -nurlxg*vol(ix,1)*( ng(ix,1,1) -
     .                                     ngnot*exp(-pcolwid/lmfp) )
            enddo
         endif
         if (i2 .lt. ixgb) then  # In gas-free region, make ng=10*ngbackg
                                 # -ng(ixgb)*exp(agdc*(ix-ixgb))
            do ix = i2, ixgb-1
	       lmfp = sqrt(2*tg(ix,1,1)/(mi(1)*nuiz(ix,1,1)*nucx(ix,1,1)))
               resng(ix,1,1)= -nurlxg*vol(ix,1)*( ng(ix,1,1)-ngnot*
     .                            exp(-pcolwid/lmfp + agdc*(ix-ixgb)) )
            enddo
         endif
      endif

      return

      end
c
c --------------------------------------------------------------------------
c END subroutine neudif
c --------------------------------------------------------------------------

c ======================================================================
c  Below neudifpg similar to neudif, except that the neutral pressure, ng*tg,
c  is the dependent variable differenced, rather than ng and tg separately
c  (ineudif = 2; the only model of the parallel RHS)
c ======================================================================
c
      subroutine neudifpg

      implicit none
      integer methgx, methgy, igsp
      real tsngxlog,tsngylog,tsngfd2,tsngfxy
      real tick,tock
      external tick, tock

      Use(Dim)      # nx,ny,ngsp
      Use(Share)    # isnonog
      Use(UEpar)    # methg,isupgon,isngon
      Use(Selec)    # i1momp,i2p,i4omp,i4momp,i5m,i5pomp,i6pomp,i8omp,i8pomp,j1,j1omp1,j2p,j4omp,j5,j5m,j5omp,j6omp,j8omp
      Use(Compla)   # ng, tg, logtg, pg, logpg, ngy0, ngy1, pgy0, pgy1, uu, up, vy, v2, vygtan, uug, uuxg, vyg
      Use(Comflo)   # fngx,fngy,fngxy,fngx4ord,fngy4ord
      Use(Conduc)   # nuiz, nuix
      Use(Comtra)   # difgx4order,difgy4order
      Use(Locflux)  # floxg,floyg,conxg,conyg
      Use(Timing)   # ttngxlog,ttngylog,ttngfd2,ttngfxy

c ------------------
      methgx = mod(methg, 10)
      methgy = methg/10

      do igsp = 1, ngsp

c *********************************************
c.... First the flux in the x-direction
c *********************************************

c ..Timing;initialize
      if(istimingon==1) tsngxlog = tick()
      call ng_cf_x_pg(i1momp, i5pomp, j4omp, j8omp, igsp, methgx, ng,
     .                tg, logtg, pg, nuix, nuiz, uu, up, vygtan, conxg,
     .                floxg)
c ..Timing; add info if timing is on
      if(istimingon==1) call acctim(ttngxlog, tock(tsngxlog))

c *******************************************************
c.... Now the flux in the y-direction
c *******************************************************

c ..Timing; initiate time for y-direction calc
      if(istimingon==1) tsngylog = tick()
      call ng_cf_y_pg(i4momp, i8pomp, j1omp1, j5omp, igsp, methgy, ng,
     .                tg, logtg, ngy0, ngy1, pgy0, pgy1, nuix, nuiz, vy,
     .                conyg, floyg)
c ..Timing; add increment if timing is on
      if(istimingon==1) call acctim(ttngylog, tock(tsngylog))

*  --------------------------------------------------------------------
*  compute the neutral particle flow
*  --------------------------------------------------------------------
c ..Timing
      if(istimingon==1) tsngfd2 = tick()

      call fd2tra (nx,ny,floxg,floyg,conxg,conyg,
     .             pg(0:nx+1,0:ny+1,igsp),fngx(0:nx+1,0:ny+1,igsp),
     .             fngy(0:nx+1,0:ny+1,igsp),0,methg)
c ..Timing
      if(istimingon==1) call acctim(ttngfd2, tock(tsngfd2))

c...  Addition for nonorthogonal mesh
      if (isnonog .eq. 1) then
c ..Timing
      if(istimingon==1) tsngfxy = tick()
         call ng_fx_nonog_pg(i1momp, min(i6pomp, nx), j1omp1,
     .                       min(j6omp, ny), igsp, methgx, ng, pg,
     .                       logpg, tg, nuix, nuiz, fngxy)
c ..Timing
      if(istimingon==1) call acctim(ttngfxy, tock(tsngfxy))

c...  Fix the total fluxes; note the loop indices same as fd2tra
         call ng_fx_lim(i1momp, i5pomp, j4omp, j8omp, igsp, ng, tg,
     .                  fngxy, fngx)
c ...   adjust y-fluxes to prevent pumpout (rows j1:j5 as today)
         call ng_fy_lim(i4omp, i8omp, j1, j5, igsp, ng, tg, ngy0, ngy1,
     .                  fngy)
      endif
c...  Finished with nonorthogonal mesh part

c...  Add 4th order radial diffusion op; damp grid-scale oscill
c...  (rows j2p:j5m limit fngy4ord to iy = 1:ny-1)
        if (abs(difgy4order(igsp)) > 1.e-50 .and. isngon(igsp)==1)
     .     call ng_fy_4ord(i4omp, i8omp, j2p, j5m, igsp, ng, fngy4ord,
     .                     fngy)

c...  Add 4th order poloidal diffusion op; damp grid-scale oscill
C...  Neighbours along the field line through ixm1/ixp1, so the cuts are
c...  crossed as the second-order fluxes cross them (T447); one X-point
c...  only: ueinit refuses difgx4order with nxpt > 1 (plate faces inside).
c...  Not covered: the periodic face nx of a periodic core (faces 1..nx-1)
c...  (columns i2p:i5m limit fngx4ord to ix = 1:nx-1)
        if (abs(difgx4order(igsp)) > 1.e-50 .and. isngon(igsp)==1)
     .     call ng_fx_4ord(i2p, i5m, j4omp, j8omp, igsp, ng, fngx4ord,
     .                     fngx)

c ... The neutral flow velocities; the inertial atoms' uu and v2
      call ng_cf_vel_pg(i1momp, i5pomp, j1omp1, j5omp, igsp, ng, up,
     .                  fngx, fngy, fngxy, uug, uuxg, vyg, vy)
c **- loop for uu just as in the previous version - needed for correct Jac?
      if (isupgon(igsp) .eq. 1) call ng_cf_uu_pg(i1momp, i6pomp, j4omp,
     .                              j6omp, igsp, uug, uuxg, up, uu, v2)

      end do   # end of igsp loop from the beginning of subroutine
      return
      end
c
c --------------------------------------------------------------------------
c END subroutine neudifpg
c --------------------------------------------------------------------------

      SUBROUTINE calc_gas_continuity_residuals
c     Stage 32 (T481 C6): the gas continuity residual resng of each
c     diffusive gas species (isupgon = 0): the face zeroing (bc_fx_zero on
c     a face list), ng_asm, and the Monte Carlo neutral flux
c     (ng_asm_mcflux); then the rows of the 1-D gas box (ng_src_gbox).
c STAGE 32 OUT resng,sng_ue,fngx IN psorg,psorcxg,psorrg,volpsorg,psgov_use,psordis,fngx,fngy,fngx_ue,fngy_ue,ng,ti,tg,nuiz,nucx,fnix
      IMPLICIT NONE
      Use(UEpar)
      Use(Selec)
      Use(Share)
      Use(Comflo)
      Use(Compla)
      Use(Dim)
      Use(Indices_domain_dcl)
      Use(Xpoint_indices)
      Use(Rhsides)
      Use(Coefeq)
      Use(Volsrc)
      Use(Comgeo)
      Use(MCN_sources)
      Use(Comtra)
      Use(Ext_neutrals)
      Use(Conduc)
      Use(Rccoef)
      integer igsp, iy, ix, nbz, imol
      integer ibz(2,5*(ny+2))

c ... The faces zeroed before the divergence, per row of the range, in
c ... today's order: the symmetry plane nxc-1:nxc+1, the limiter face
c ... ix_lim above iy_lims, the face ixrb(1)+1 of a disconnected double
c ... null
      nbz = 0
      do iy = j2omp, j5omp
         if ((isudsym==1.or.geometry.eq.'dnXtarget') .and. nxc > 1) then
            do ix = nxc-1, nxc+1
               nbz = nbz + 1
               ibz(1,nbz) = ix
               ibz(2,nbz) = iy
            enddo
         endif
         if (islimon.ne.0 .and. iy.ge.iy_lims) then
            nbz = nbz + 1
            ibz(1,nbz) = ix_lim
            ibz(2,nbz) = iy
         endif
         if (nxpt==2 .and. ixmxbcl==1) then
            nbz = nbz + 1
            ibz(1,nbz) = ixrb(1)+1
            ibz(2,nbz) = iy
         endif
      enddo

c.... Calculate the residual for the gas equation for diffusive neutral case

      do igsp = 1, ngsp
      if (isupgon(igsp).eq.0) then
        call bc_fx_zero(nbz, ibz, igsp, ngsp, fngx)
c ...   the molecules' dissociation source enters the atoms' row
        imol = 0
        if (igsp.eq.1 .and. ishymol.eq.1) imol = 1
        call ng_asm(i2omp, i5omp, j2omp, j5omp, igsp, imol, cngsor,
     .              cfneutdiv, cfneutdiv_fng, fluxfacy, psorg, psorcxg,
     .              psorrg, volpsorg, psgov_use, psordis, fngx, fngy,
     .              resng)
c ... IJ 2016/10/19 add MC neut flux if flags set
        if (get_neutral_moments .and. cmneutdiv_fng .ne. 0.0)
     .     call ng_asm_mcflux(i2omp, i5omp, j2omp, j5omp, igsp,
     .              cmneutdiv, cmneutdiv_fng, fluxfacy, fngx_ue,
     .              fngy_ue, ng, ti, sng_ue, resng)
      endif

      end do   # end of igsp loop from the beginning of subroutine

c...  Special coding for the 1-D gas-box model
      if (is1D_gbx.eq.1) call ng_src_gbox(i2, i5, tg, ng, nuiz, nucx,
     .                                    fnix, resng)

      END SUBROUTINE calc_gas_continuity_residuals


      SUBROUTINE ng_asm(ixs, ixe, iys, iye, igsp, imol, cngsor,
     .     cfneutdiv, cfneutdiv_fng, fluxfacy, psorg, psorcxg, psorrg,
     .     volpsorg, psgov_use, psordis, fngx, fngy, resng)
c     The gas continuity residual of species igsp: the sources (with
c     imol = 1 the dissociation source psordis(,,2) of the molecules),
c     minus cfneutdiv*cfneutdiv_fng times the divergence of fngx, fngy
c REACH resng <- fngx x -1:0 y 0:0 ; fngy x 0:0 y -1:0
c REACH resng <- psorg x 0:0 y 0:0 ; psorcxg x 0:0 y 0:0 ; psorrg x 0:0 y 0:0 ; volpsorg x 0:0 y 0:0
c REACH resng <- psgov_use x 0:0 y 0:0 ; psordis x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, ngsp, nispdis
      use Comgeo, only: vol
      use Selec, only: ixm1
      integer, intent(in) :: ixs, ixe, iys, iye, igsp, imol
      real, intent(in) :: cngsor, cfneutdiv, cfneutdiv_fng, fluxfacy
      real, intent(in) :: psorg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: psorcxg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: psorrg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: volpsorg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: psgov_use(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: psordis(0:nx+1,0:ny+1,1:nispdis)
      real, intent(in) :: fngx(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: fngy(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: resng(0:nx+1,0:ny+1,1:ngsp)
      integer ix, iy, ix1
        do iy = iys, iye
          do ix = ixs, ixe
            ix1 = ixm1(ix,iy)

c ... 2016/09/16 IJ: coding to blend MC neutral flux !!! here ***
c ... is it correct to use ng instead of ni??? i.e. will ng enter jacobian?
            resng(ix,iy,igsp) = cngsor * (psorg(ix,iy,igsp) +
     .               psorcxg(ix,iy,igsp) + psorrg(ix,iy,igsp))
     .             + volpsorg(ix,iy,igsp)
     .             + psgov_use(ix,iy,igsp)*vol(ix,iy)
            if (imol .eq. 1)
     .          resng(ix,iy,igsp) = resng(ix,iy,igsp)+psordis(ix,iy,2)
            resng(ix,iy,igsp) = resng(ix,iy,igsp) - cfneutdiv*
     .          cfneutdiv_fng*((fngx(ix,iy,igsp) - fngx(ix1,iy, igsp)) +
     .          fluxfacy*(fngy(ix,iy,igsp) - fngy(ix,iy-1,igsp)) )
            end do
        end do
      return
      END SUBROUTINE ng_asm


      SUBROUTINE ng_asm_mcflux(ixs, ixe, iys, iye, igsp, cmneutdiv,
     .     cmneutdiv_fng, fluxfacy, fngx_ue, fngy_ue, ng, ti, sng_ue,
     .     resng)
c     The Monte Carlo neutral flux (get_neutral_moments with
c     cmneutdiv_fng .ne. 0): sng_ue(,,1) = -div(fngx_ue, fngy_ue) of slot
c     1; resng(,,igsp) += cmneutdiv*cmneutdiv_fng*sng_ue(,,igsp), as
c     today (slot igsp, not 1: a gas species igsp > nfl reads past
c     sng_ue, findings T481)
c REACH resng <- fngx_ue x -1:0 y 0:0 ; fngy_ue x 0:0 y -1:0 ; ng x 0:0 y 0:0 ; ti x 0:0 y 0:0
c REACH sng_ue <- fngx_ue x -1:0 y 0:0 ; fngy_ue x 0:0 y -1:0 ; ng x 0:0 y 0:0 ; ti x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, ngsp
      use MCN_dim, only: nfl
      use Selec, only: ixm1
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: cmneutdiv, cmneutdiv_fng, fluxfacy
      real, intent(in) :: fngx_ue(0:nx+1,0:ny+1,1:nfl)
      real, intent(in) :: fngy_ue(0:nx+1,0:ny+1,1:nfl)
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: ti(0:nx+1,0:ny+1)
      real, intent(inout) :: sng_ue(0:nx+1,0:ny+1,1:nfl)
      real, intent(inout) :: resng(0:nx+1,0:ny+1,1:ngsp)
      integer ix, iy, ix1, jfld
        do iy = iys, iye
          do ix = ixs, ixe
            ix1 = ixm1(ix,iy)
               jfld=1
               sng_ue(ix,iy,jfld) = - (
     .                     (fngx_ue(ix,iy,jfld)-fngx_ue(ix1,iy, jfld))
     .           +fluxfacy*(fngy_ue(ix,iy,jfld)-fngy_ue(ix,iy-1,jfld)) )
     .           *( (ng(ix,iy,jfld)*ti(ix,iy))/
     .                                  (ng(ix,iy,jfld)*ti(ix,iy)) )
               resng(ix,iy,igsp) = resng(ix,iy,igsp) +
     .                     cmneutdiv*cmneutdiv_fng*sng_ue(ix,iy,igsp)
            end do
        end do
      return
      END SUBROUTINE ng_asm_mcflux


      SUBROUTINE ng_src_gbox(ixs, ixe, tg, ng, nuiz, nucx, fnix, resng)
c     The 1-D gas-box model (is1D_gbx = 1): the atom rows of iy = 1 relax
c     ng to a profile set by the recycled flux fnix(nx,1,1) and the
c     ionization along the row; ixs:ixe are i2:i5 (gas-free cells from
c     ixs, gas-box cells from ixgb when ixe+1 > ixgb)
c REACH resng <- tg x row y 0:0 ; nuiz x row y 0:0 ; nucx x row y 0:0 ; fnix x row y 0:0 ; ng x 0:0 y 0:0 if is1D_gbx == 1
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      use Comgeo, only: vol, gx, sx
      use Compla, only: mi
      use Rccoef, only: recycp
      use UEpar, only: ixgb, pcolwid, agdc, nurlxg, ngbackg
      integer, intent(in) :: ixs, ixe
      real, intent(in) :: tg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nucx(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: fnix(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: resng(0:nx+1,0:ny+1,1:ngsp)
      integer ix
      real tnuiz, lmfp, ngnot
         tnuiz = 0.
         do ix = 0, ixgb-1
            lmfp = sqrt(2*tg(ix,1,1)/(mi(1)*nuiz(ix,1,1)*nucx(ix,1,1)))
            tnuiz = tnuiz + exp(-pcolwid/lmfp + agdc*(ix-ixgb))*
     .                                         nuiz(ix,1,1)/gx(ix,1)
         enddo        
         do ix = ixgb, nx+1
            lmfp = sqrt(2*tg(ix,1,1)/(mi(1)*nuiz(ix,1,1)*nucx(ix,1,1)))
            tnuiz = tnuiz + exp(-pcolwid/lmfp)*nuiz(ix,1,1)/gx(ix,1)
         enddo
         ngnot = max( recycp(1)*fnix(nx,1,1)/(sx(nx,1)*tnuiz),
     .                                                    ngbackg(1) )
         if (ixe+1 .gt. ixgb) then  # In gas-box region; i5+1 to be safe
            do ix = ixgb, nx+1
               lmfp = sqrt(2*tg(ix,1,1)/(mi(1)*nuiz(ix,1,1)*nucx(ix,1,1)))
               resng(ix,1,1) = -nurlxg*vol(ix,1)*( ng(ix,1,1) -
     .                                     ngnot*exp(-pcolwid/lmfp) )
            enddo
         endif
         if (ixs .lt. ixgb) then  # In gas-free region, make ng=10*ngbackg
                                 # -ng(ixgb)*exp(agdc*(ix-ixgb))
            do ix = ixs, ixgb-1
               lmfp = sqrt(2*tg(ix,1,1)/(mi(1)*nuiz(ix,1,1)*nucx(ix,1,1)))
               resng(ix,1,1)= -nurlxg*vol(ix,1)*( ng(ix,1,1)-ngnot*
     .                            exp(-pcolwid/lmfp + agdc*(ix-ixgb)) )
            enddo
         endif
      return
      END SUBROUTINE ng_src_gbox


c --------------------------------------------------------------------------
c   Below subroutine neudifl is just like subroutine neudif, except that the
c   log of the gas density is used, and then converted back to give the
c   physically meaningful gas variables (flux, velocity, etc)
c   (ineudif = 3)
c --------------------------------------------------------------------------

      subroutine neudifl

      implicit none
      integer methgx, methgy, igsp, ix, iy, ix1
      real tnuiz, ngnot, lmfp
      Use(Dim)      # nx,ny,ngsp,nxpt
      Use(Share)    # geometry,nxc,isnonog,islimon,ix_lim,iy_lims
      Use(UEpar)    # methg,isupgon,ishymol,is1D_gbx,ixgb,pcolwid,agdc,nurlxg,ngbackg
      Use(Coefeq)   # cngsor
      Use(Rccoef)   # recycp
      Use(Selec)    # i1,i2,i4,i5,i6,i8,j1,j2,j4,j5,j6,j8,ixm1
      Use(Comgeo)   # vol, gx, sx
      Use(Compla)   # mi, ng, tg, logtg, lng, ngy0, ngy1, uu, up, vy, vygtan, uug, vyg
      Use(Comflo)   # fngx,fngy,flngx,flngy,flngxy,fnix
      Use(Conduc)   # nuiz, nucx, nuix
      Use(Rhsides)  # resng,psorg,psorcxg,psorrg,psordis
      Use(Comtra)   # fluxfacy
      Use(Locflux)  # floxg,floyg,conxg,conyg
      Use(Indices_domain_dcl)    # ixmxbcl
      Use(Xpoint_indices)      # ixrb
      Use(Volsrc)   # volpsorg,psgov_use

c ------------------
      methgx = mod(methg, 10)
      methgy = methg/10

      do igsp = 1, ngsp

c.... The x and y face coefficients
      call ng_cf_x_log(i1, i5, j4, j8, igsp, tg, logtg, lng, nuix, nuiz,
     .                 uu, up, vygtan, conxg, floxg)
      call ng_cf_y_log(i4, i8, j1, j5, igsp, methgy, tg, logtg, lng,
     .                 ngy0, ngy1, nuix, nuiz, vy, conyg, floyg)

*  --------------------------------------------------------------------
*  compute the neutral particle flow
*  --------------------------------------------------------------------

      call fd2tra (nx,ny,floxg,floyg,conxg,conyg,
     .             lng(0:nx+1,0:ny+1,igsp),flngx(0:nx+1,0:ny+1,igsp),
     .             flngy(0:nx+1,0:ny+1,igsp),0,methg)

c...  Addition for nonorthogonal mesh
      if (isnonog .eq. 1) then
         call ng_fx_nonog_log(i1, min(i6, nx), j1, min(j6, ny), igsp,
     .                        lng, tg, nuix, nuiz, flngxy)
c...  Fix the total fluxes; note the loop indices same as fd2tra
         call ng_fx_nonog_sub(i1, i5, j4, j8, igsp, flngxy, flngx)
      endif
c...  Finished with nonorthogonal mesh part

c ... The neutral flow velocities; the inertial atoms' uu
      call ng_cf_vel_log(i1, i5, j1, j5, igsp, flngx, flngy, uug, vyg,
     .                   vy)
c **- loop for uu just as in the previous version - needed for correct Jac?
      if (isupgon(igsp) .eq. 1) call ng_cf_uu_n(i1, i6, j4, j6, igsp,
     .                                           uug, uu)

c.... Calculate the particle flux, fnix,y, from flux of lng, i.e., flngx,y
      call ng_fx_from_log(i1, i5, j4, j8, igsp, lng, flngx, fngx)
c ...   now do fniy
      call ng_fy_from_log(i4, i8, j1, j5, igsp, lng, flngy, fngy)

c.... Calculate the residual for the gas equation for diffusive neutral case

      if (isupgon(igsp).eq.0) then
         do iy = j2, j5
            if ((isudsym==1.or.geometry.eq.'dnXtarget') .and. nxc > 1) then
	      fngx(nxc-1,iy,igsp) = 0.
	      fngx(nxc,  iy,igsp) = 0.
	      fngx(nxc+1,iy,igsp) = 0.
	    endif
            if (islimon.ne.0.and.iy.ge.iy_lims) fngx(ix_lim,iy,igsp)=0.
            if (nxpt==2.and.ixmxbcl==1) fngx(ixrb(1)+1,iy,igsp)=0.
                   do ix = i2, i5
               ix1 = ixm1(ix,iy)
               resng(ix,iy,igsp) = cngsor * (psorg(ix,iy,igsp) +
     .                         psorcxg(ix,iy,igsp) + psorrg(ix,iy,igsp))
     .                       + volpsorg(ix,iy,igsp)                     
     .                       - fngx(ix,iy,igsp) + fngx(ix1,iy  ,igsp)
     .             - fluxfacy*(fngy(ix,iy,igsp) - fngy(ix ,iy-1,igsp))
     .                       + psgov_use(ix,iy,igsp)*vol(ix,iy)

               if (igsp.eq.1 .and. ishymol.eq.1)  
     .              resng(ix,iy,igsp) = resng(ix,iy,igsp)+psordis(ix,iy,2)
            end do
        end do
      endif

      end do # end of igsp loop from the beginning of subroutine

c...  Special coding for the 1-D gas-box model
      if (is1D_gbx.eq.1) then
         tnuiz = 0.
         do ix = 0, ixgb-1
	   lmfp = sqrt(2*tg(ix,1,1)/(mi(1)*nuiz(ix,1,1)*nucx(ix,1,1)))
            tnuiz = tnuiz + exp(-pcolwid/lmfp + agdc*(ix-ixgb))*
     .                                         nuiz(ix,1,1)/gx(ix,1)
         enddo        
         do ix = ixgb, nx+1
	   lmfp = sqrt(2*tg(ix,1,1)/(mi(1)*nuiz(ix,1,1)*nucx(ix,1,1)))
            tnuiz = tnuiz + exp(-pcolwid/lmfp)*nuiz(ix,1,1)/gx(ix,1)
         enddo
         ngnot = max( recycp(1)*fnix(nx,1,1)/(sx(nx,1)*tnuiz),
     .                                                    ngbackg(1) )
         if (i5+1 .gt. ixgb) then  # In gas-box region; i5+1 to be safe
            do ix = ixgb, nx+1
	      lmfp = sqrt(2*tg(ix,1,1)/(mi(1)*nuiz(ix,1,1)*nucx(ix,1,1)))
               resng(ix,1,1) = -nurlxg*vol(ix,1)*( ng(ix,1,1) -
     .                                     ngnot*exp(-pcolwid/lmfp) )
            enddo
         endif
         if (i2 .lt. ixgb) then  # In gas-free region, make ng=10*ngbackg
                                 # -ng(ixgb)*exp(agdc*(ix-ixgb))
            do ix = i2, ixgb-1
	      lmfp = sqrt(2*tg(ix,1,1)/(mi(1)*nuiz(ix,1,1)*nucx(ix,1,1)))
               resng(ix,1,1)= -nurlxg*vol(ix,1)*( ng(ix,1,1)-ngnot*
     .                            exp(-pcolwid/lmfp + agdc*(ix-ixgb)) )
            enddo
         endif
      endif

      return

      end
c
c --------------------------------------------------------------------------
c END subroutine neudifl
c --------------------------------------------------------------------------
c --------------------------------------------------------------------------
      subroutine neudifo

c ..  Older version of neudif where the gas velocities are deduced from
c ..  the gas fluxes and then used to form fnix if isupgon(igsp)=1
c ..  (ineudif not 1, 2 or 3)

      implicit none
      integer methgx, methgy, igsp, ix, iy, ix1
      real tnuiz, ngnot, lmfp
      Use(Dim)      # nx,ny,ngsp,nxpt
      Use(Share)    # geometry,nxc,isnonog,islimon,ix_lim,iy_lims
      Use(UEpar)    # methg,isupgon,ishymol,is1D_gbx,ixgb,pcolwid,agdc,nurlxg,ngbackg
      Use(Coefeq)   # cngsor
      Use(Rccoef)   # recycp
      Use(Selec)    # i1,i2,i4,i5,i6,i8,j1,j2,j4,j5,j6,j8,ixm1
      Use(Comgeo)   # vol, gx, sx
      Use(Compla)   # mi, ng, tg, logtg, logng, ngy0, ngy1, uu, up, vy, vygtan, uug, vyg
      Use(Comflo)   # fngx,fngy,fngxy,fnix
      Use(Conduc)   # nuiz, nucx, nuix
      Use(Rhsides)  # resng,psorg,psorcxg,psorrg,psordis
      Use(Locflux)  # floxg,floyg,conxg,conyg
      Use(Indices_domain_dcl)    # ixmxbcl
      Use(Xpoint_indices)      # ixrb
      Use(Volsrc)   # volpsorg,psgov_use

c ------------------
      methgx = mod(methg, 10)
      methgy = methg/10

      do igsp = 1, ngsp

c.... The x and y face coefficients
      call ng_cf_x_old(i1, i5, j4, j8, igsp, methgx, ng, tg, logtg,
     .                 nuix, nuiz, uu, vygtan, conxg, floxg)
      call ng_cf_y_old(i4, i8, j1, j5, igsp, methgy, tg, logtg, ngy0,
     .                 ngy1, nuix, nuiz, vy, conyg, floyg)

*  --------------------------------------------------------------------
*  compute the neutral particle flow
*  --------------------------------------------------------------------

      call fd2tra (nx,ny,floxg,floyg,conxg,conyg,
     .             ng(0:nx+1,0:ny+1,igsp),fngx(0:nx+1,0:ny+1,igsp),
     .             fngy(0:nx+1,0:ny+1,igsp),0,methg)

c ... Calculate the neutral flow velocity from v = flux/ng
      call ng_cf_vel_old(i1, i5, j1, j5, igsp, ng, fngx, fngy, uug, vyg,
     .                   vy)

c ... For nonorthogonal mesh and diffusive neutrals, limit fngy for pump out
      if (isnonog.eq.1 .and. isupgon(igsp).eq.0)
     .   call ng_fy_lim_old(i4, i8, j1, j5, igsp, ng, fngy)

c...  Addition for nonorthogonal mesh
      if (isnonog .eq. 1) then
         call ng_fx_nonog_old(i1, min(i6, nx), j1, min(j6, ny), igsp,
     .                        methgx, ng, logng, tg, nuix, nuiz, fngxy)
c...  Fix the total fluxes; note the loop indices same as fd2tra
c...  Dont bother if  solving the neutral momentum equation
         if (isupgon(igsp).eq.0) call ng_fx_lim_old(i1, i5, j4, j8, igsp,
     .                                    ng, fngxy, fngx)
      endif
c...  Finished with nonorthogonal mesh part

c.... Calculate the residual or right-hand-side for the gas equation

      if (isupgon(igsp).eq.0) then
         do iy = j2, j5
            if ((isudsym==1.or.geometry.eq.'dnXtarget') .and. nxc > 1) then
	      fngx(nxc-1,iy,igsp) = 0.
	      fngx(nxc,  iy,igsp) = 0.
	      fngx(nxc+1,iy,igsp) = 0.
	    endif
            if (islimon.ne.0.and.iy.ge.iy_lims) fngx(ix_lim,iy,igsp)=0.
            if (nxpt==2.and.ixmxbcl==1) fngx(ixrb(1)+1,iy,igsp)=0.
                   do ix = i2, i5
               ix1 = ixm1(ix,iy)
               resng(ix,iy,igsp) = cngsor * (psorg(ix,iy,igsp) +
     .                         psorcxg(ix,iy,igsp) + psorrg(ix,iy,igsp))
     .                       + volpsorg(ix,iy,igsp)                     
     .                       - fngx(ix,iy,igsp) + fngx(ix1,iy  ,igsp)
     .                       - fngy(ix,iy,igsp) + fngy(ix ,iy-1,igsp)
     .                       + psgov_use(ix,iy,igsp)*vol(ix,iy)
               if (igsp.eq.1 .and. ishymol.eq.1) 
     .              resng(ix,iy,igsp) = resng(ix,iy,igsp)-psordis(ix,iy,2)
            end do
        end do
      else if (isupgon(igsp).eq.1) then

c --- Form the poloidal velocity uu(,,2) from
c --- a) the projection of the neutral parallel velocity up(,,2),
c --- b) the projection of the 2-direction gas velocity and
c --- c) vygtan, the grad(T) part of the non-orth diffusive radial velocity.
c --- d) fngxy, the grad(n) part of the non-orth diffusive radial velocity.
         call ng_cf_uu_old(i1, i6, j4, j6, igsp, ng, up, uug, vygtan,
     .                     fngxy, uu)
      end if

      end do

c...  Special coding for the 1-D gas-box model
      if (is1D_gbx.eq.1) then
         tnuiz = 0.
         do ix = 0, ixgb-1
	    lmfp = sqrt(2*tg(ix,1,1)/(mi(1)*nuiz(ix,1,1)*nucx(ix,1,1)))
            tnuiz = tnuiz + exp(-pcolwid/lmfp + agdc*(ix-ixgb))*
     .                                          nuiz(ix,1,1)/gx(ix,1)
         enddo        
         do ix = ixgb, nx+1
	    lmfp = sqrt(2*tg(ix,1,1)/(mi(1)*nuiz(ix,1,1)*nucx(ix,1,1)))
            tnuiz = tnuiz + exp(-pcolwid/lmfp)*nuiz(ix,1,1)/gx(ix,1)
         enddo
         ngnot = max( recycp(1)*fnix(nx,1,1)/(sx(nx,1)*tnuiz),
     .                                                    ngbackg(1) )
         if (i5+1 .gt. ixgb) then  # In gas-box region; i5+1 to be safe
            do ix = ixgb, nx+1
	       lmfp = sqrt(2*tg(ix,1,1)/(mi(1)*nuiz(ix,1,1)*nucx(ix,1,1)))
               resng(ix,1,1) = -nurlxg*vol(ix,1)*( ng(ix,1,1) -
     .                                     ngnot*exp(-pcolwid/lmfp) )
            enddo
         endif
         if (i2 .lt. ixgb) then  # In gas-free region, make ng=10*ngbackg
                                 # -ng(ixgb)*exp(agdc*(ix-ixgb))
            do ix = i2, ixgb-1
	       lmfp = sqrt(2*tg(ix,1,1)/(mi(1)*nuiz(ix,1,1)*nucx(ix,1,1)))
               resng(ix,1,1)= -nurlxg*vol(ix,1)*( ng(ix,1,1)-ngnot*
     .                            exp(-pcolwid/lmfp + agdc*(ix-ixgb)) )
            enddo
         endif
      endif

      return

      end
c
c --------------------------------------------------------------------------
c END subroutine neudifo - old version of neudif
c --------------------------------------------------------------------------

c ======================================================================
c  The kernels of stage 15 (T481 C6). Each is today's loop nest on the
c  range ixs:ixe x iys:iye of its dispatch above; the arrays pandf
c  computes come in as arguments, static geometry and user inputs
c  through use-only lists (choices T481, C4 precedent).
c ======================================================================

      SUBROUTINE ng_cf_x_n(ixs, ixe, iys, iye, igsp, methgx, ng, tg,
     .     logtg, nuix, nuiz, uu, up, vygtan, conxg, floxg)
c     The x-face gas coefficients of ineudif = 1 (neudif): the
c     diffusion conductance conxg and the convective floxg (thermal
c     force, the non-orthogonal grad T velocity vygtan, the atoms'
c     parallel part with isupgon, the CX ion drag), flux limited;
c     conxg(nx+1,iy) = 0 on each row
c REACH conxg <- ng x 0:+1 y 0:0 ; tg x 0:+1 y 0:0 ; nuix x 0:+1 y 0:0 ; nuiz x 0:+1 y 0:0 ; up x 0:0 y 0:0
c REACH conxg <- logtg x 0:+1 y -1:+1 if isnonog == 1
c REACH floxg <- ng x 0:+1 y 0:0 ; tg x 0:+1 y 0:0 ; nuix x 0:+1 y 0:0 ; nuiz x 0:+1 y 0:0 ; up x 0:0 y 0:0 ; uu x 0:0 y 0:0
c REACH floxg <- logtg x 0:+1 y -1:+1 if isnonog == 1
c REACH vygtan <- logtg x 0:+1 y -1:+1 ; tg x 0:+1 y 0:0 ; nuix x 0:+1 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp, nxpt
      use Coefeq, only: lgmax, cdifg, rld2dxg, cngfx, cngflox
      use Comgeo, only: sx, gx, gxf, rrv, dxnog
      use Compla, only: mg
      use Comtra, only: flalfgxa, flalfgx, isgasdc, difcng, gcfacgx
      use Comtra, only: flgamg, isdifxg_aug
      use Indices_domain_dcl, only: ixmxbcl, ixmnbcl
      use Locflux, only: fgtdx
      use Noggeo, only: fym, fy0, fyp, fymx, fypx, cosangfx
      use Phyvar, only: ev, rt8opi
      use Selec, only: ixp1, stretcx
      use Share, only: isnonog, islimon, ix_lim, iy_lims, cutlo
      use UEpar, only: temin, qfl, csh, isupgon, iigsp, qsh
      use Xpoint_indices, only: ixrb, ixlb
      integer, intent(in) :: ixs, ixe, iys, iye, igsp, methgx
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: tg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: logtg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuix(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: uu(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: vygtan(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: conxg(0:nx+1,0:ny+1)
      real, intent(inout) :: floxg(0:nx+1,0:ny+1)
      integer iy, ix, iy1, iy2, ix2, ix4, ix6, jx
      real t0, t1, vtn, vtnp, nu1, nu2, qtgf, grdnv, nconv, qr
      real flxlimpl
      logical closed_face
      real ave
      ave(t0,t1) = 2*t0*t1 / (cutlo+t0+t1)
      do iy = iys, iye
         do ix = ixs, ixe
            iy1 = max(0,iy-1)
            iy2 = min(ny+1,iy+1)
            ix2 = ixp1(ix,iy)
            ix4 = ixp1(ix,iy1)
            ix6 = ixp1(ix,iy2)
            t0 = max(tg(ix,iy,igsp),temin*ev)
            t1 = max(tg(ix2,iy,igsp),temin*ev)
            vtn = sqrt( t0/mg(igsp) )
            vtnp = sqrt( t1/mg(igsp) )
            nu1 = nuix(ix,iy,igsp) + vtn/lgmax(igsp)
            nu2 = nuix(ix2,iy,igsp) + vtnp/lgmax(igsp)
            qfl = flxlimpl(ix,iy,flalfgxa(ix,igsp),flalfgx(igsp)) * sx(ix,iy) * (vtn + vtnp)*rt8opi*
     .           (ng(ix,iy,igsp)*gx(ix,iy) + ng(ix2,iy,igsp)*gx(ix2,iy))
     .                                      / (8*(gx(ix,iy)+gx(ix2,iy)))
            csh = (1-isgasdc) * cdifg(igsp) * sx(ix,iy) * gxf(ix,iy) *
     .                ave( stretcx(ix,iy)*vtn**2/nu1,
     .                     stretcx(ix2,iy)*vtnp**2/nu2 ) +
     .              isgasdc * sx(ix,iy) * gxf(ix,iy) * difcng +
     .                        rld2dxg(igsp)**2*sx(ix,iy)*(1/gxf(ix,iy))*
     .                          0.5*(nuiz(ix,iy,igsp)+nuiz(ix2,iy,igsp))
            qtgf = cngfx(igsp) * flxlimpl(ix,iy,fgtdx(ix),1.) * sx(ix,iy) *
     .            ave( stretcx(ix,iy)*gx(ix,iy)/nu1 ,
     .                 stretcx(ix2,iy)*gx(ix2,iy)/nu2 )
     .                     * (vtn**2 - vtnp**2)
            if (isupgon(igsp).eq.1) then # only 2->pol project.;up has rest
               csh = csh*(1 - rrv(ix,iy)**2)
               qtgf = qtgf*(1 - rrv(ix,iy)**2)
            endif
            vygtan(ix,iy,igsp) = 0.  # vygtan is grad(T) rad vel on x-face
            if (isnonog .eq. 1 .and. iy .le. ny) then
                  grdnv =(    ( fym (ix,iy,1)*logtg(ix2,iy1,igsp) +
     .                          fy0 (ix,iy,1)*logtg(ix2,iy ,igsp) +
     .                          fyp (ix,iy,1)*logtg(ix2,iy2,igsp) +
     .                          fymx(ix,iy,1)*logtg(ix ,iy1,igsp) +
     .                          fypx(ix,iy,1)*logtg(ix, iy2,igsp) )
     .                       -( fym (ix,iy,0)*logtg(ix ,iy1,igsp) +
     .                          fy0 (ix,iy,0)*logtg(ix ,iy ,igsp) +
     .                          fyp (ix,iy,0)*logtg(ix ,iy2,igsp) + 
     .                          fymx(ix,iy,0)*logtg(ix4,iy1,igsp) +
     .                          fypx(ix,iy,0)*logtg(ix6,iy2,igsp) ) )/ 
     .                                                      dxnog(ix,iy)
               vygtan(ix,iy,igsp) = exp( 0.5*
     .                     (logtg(ix2,iy,igsp)+logtg(ix,iy,igsp)) )*
     .                      ( cngfx(igsp) / (mg(igsp)*0.5*(nu1+nu2)) ) *
     .                                     ( grdnv/cosangfx(ix,iy) - 
     .                       (logtg(ix2,iy,igsp) - logtg(ix,iy,igsp))
     .                                                 * gxf(ix,iy) ) 
             if (islimon.eq.1.and. ix.eq.ix_lim.and. iy.ge.iy_lims) then
               vygtan(ix,iy,igsp) = 0.
             endif
             if (nxpt==2 .and. ix==ixrb(1)+1 .and. ixmxbcl==1) then
               vygtan(ix,iy,igsp) = 0.
             endif
            endif
c --- In the neutral momentum case we are after the 2-direction flux,
c --- which has no non-orthogonal part.
            qtgf = qtgf - vygtan(ix,iy,igsp)*sx(ix,iy)
            if (isupgon(igsp) .eq. 1) then
              qtgf = qtgf + rrv(ix,iy)*up(ix,iy,iigsp)*sx(ix,iy)
            endif
            nconv = 2.0*(ng(ix,iy,igsp)*ng(ix2,iy,igsp)) /
     .                  (ng(ix,iy,igsp)+ng(ix2,iy,igsp))
c...   Use upwind for "convective" grad T term if methgx .ne. 2
            if(methgx.ne.2) nconv =
     .                         ng(ix ,iy,igsp)*0.5*(1+sign(1.,qtgf)) +
     .                         ng(ix2,iy,igsp)*0.5*(1-sign(1.,qtgf))
            qsh = csh * (ng(ix,iy,igsp)-ng(ix2,iy,igsp)) + qtgf * nconv
            qr = abs(qsh/qfl)
c...  Because guard-cell values may be distorted from B.C., possibly omit terms on
c...  bndry face - should not matter(just set BC) except for guard-cell values
            do jx = 1, nxpt
               if ( (ix==ixlb(jx).and.ixmnbcl==1) .or.
     .              (ix==ixrb(jx).and.ixmxbcl==1.and..not.closed_face(ix,iy)) ) then
                  qr = gcfacgx*qr
                  qtgf = gcfacgx*qtgf
               endif
            enddo
            conxg(ix,iy) = csh / (1 + qr**flgamg)**(1/flgamg)
            if (isdifxg_aug .eq. 1) conxg(ix,iy) = csh*(1+qr) #augment diffusion

c...  the temperature gradient term is included in floxg
            floxg(ix,iy) = qtgf / (1 + qr**flgamg)**(1/flgamg)
c...  now add the convective velocity for charge-exchange neutrals
         if(igsp .eq. 1) floxg(ix,iy) = 
     .              floxg(ix,iy) + cngflox(1)*sx(ix,iy)*uu(ix,iy,1)

        end do
         conxg(nx+1,iy) = 0
      end do
      return
      END SUBROUTINE ng_cf_x_n


      SUBROUTINE ng_cf_y_n(ixs, ixe, iys, iye, igsp, methgy, tg, logtg,
     .     ngy0, ngy1, nuix, nuiz, vy, conyg, floyg)
c     The y-face gas coefficients of ineudif = 1 (neudif): conyg and
c     floyg (thermal force; with isnonog the face temperatures from
c     the corner cells), flux limited; ngy0/ngy1 are the face
c     interpolants of convsr_aux2
c REACH conyg <- tg x 0:0 y 0:+1 ; ngy0 x 0:0 y 0:0 ; ngy1 x 0:0 y 0:0 ; nuix x 0:0 y 0:+1 ; nuiz x 0:0 y 0:+1
c REACH conyg <- tg x -1:+1 y 0:+1 ; logtg x -1:+1 y 0:+1 if isnonog == 1
c REACH floyg <- tg x 0:0 y 0:+1 ; ngy0 x 0:0 y 0:0 ; ngy1 x 0:0 y 0:0 ; nuix x 0:0 y 0:+1 ; nuiz x 0:0 y 0:+1 ; vy x 0:0 y 0:0
c REACH floyg <- tg x -1:+1 y 0:+1 ; logtg x -1:+1 y 0:+1 if isnonog == 1
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      use Coefeq, only: lgmax, cdifg, rld2dyg, cngfy, cngfloy
      use Comgeo, only: sy, gy, dynog, gyf
      use Compla, only: mg
      use Comtra, only: flalfgya, isgasdc, difcng, gcfacgy, flgamg
      use Comtra, only: isdifyg_aug
      use Indices_domain_dcl, only: iymnbcl, iymxbcl
      use Locflux, only: fgtdy
      use Noggeo, only: fxm, fx0, fxp, fxmy, fxpy
      use Phyvar, only: ev, rt8opi
      use Selec, only: ixm1, ixp1
      use Share, only: isnonog, cutlo
      use UEpar, only: temin, qfl, csh, isintlog, qsh
      integer, intent(in) :: ixs, ixe, iys, iye, igsp, methgy
      real, intent(in) :: tg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: logtg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: ngy0(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: ngy1(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuix(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: vy(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: conyg(0:nx+1,0:ny+1)
      real, intent(inout) :: floyg(0:nx+1,0:ny+1)
      integer iy, ix
      real t0, t1, vtn, vtnp, nu1, nu2, qtgf, ty0, ty1, nconv, qr
      real ave
      ave(t0,t1) = 2*t0*t1 / (cutlo+t0+t1)
      do iy = iys, iye
         do ix = ixs, ixe
	    t0 = max(tg(ix,iy,igsp),temin*ev)
	    t1 = max(tg(ix,iy+1,igsp),temin*ev)
            vtn = sqrt( t0/mg(igsp) )
            vtnp = sqrt( t1/mg(igsp) )
            nu1 = nuix(ix,iy,igsp) + vtn/lgmax(igsp)
            nu2 = nuix(ix,iy+1,igsp) + vtnp/lgmax(igsp)
            qfl = flalfgya(iy,igsp) * sy(ix,iy) * (vtn + vtnp)*rt8opi*
     .                              ( ngy0(ix,iy,igsp)*gy(ix,iy) + 
     .                                ngy1(ix,iy,igsp)*gy(ix,iy+1) ) / 
     .                                     (8*(gy(ix,iy)+gy(ix,iy+1)))
             csh = (1-isgasdc) * cdifg(igsp) *sy(ix,iy)/(dynog(ix,iy)) *
     .                                  ave(vtn**2/nu1, vtnp**2/nu2) +
     .            isgasdc * sy(ix,iy) * gyf(ix,iy) * difcng +
     .                      rld2dyg(igsp)**2*sy(ix,iy)*(1/gyf(ix,iy))*
     .                       0.5*(nuiz(ix,iy,igsp)+nuiz(ix,iy+1,igsp))
            qtgf = cngfy(igsp) * fgtdy(iy) * sy(ix,iy) * 
     .                            ave(gy(ix,iy)/nu1, gy(ix,iy+1)/nu2)
     .                                      * (vtn**2 - vtnp**2)
            if (isnonog.eq.1 .and. iy.le.ny) then
              if (isintlog .eq. 0 ) then
                ty0 = fxm (ix,iy,0)*tg(ixm1(ix,iy)  ,iy  ,igsp) + 
     .                fx0 (ix,iy,0)*tg(ix           ,iy  ,igsp) +
     .                fxp (ix,iy,0)*tg(ixp1(ix,iy)  ,iy  ,igsp) +
     .                fxmy(ix,iy,0)*tg(ixm1(ix,iy+1),iy+1,igsp) +
     .                fxpy(ix,iy,0)*tg(ixp1(ix,iy+1),iy+1,igsp)
                ty1 = fxm (ix,iy,1)*tg(ixm1(ix,iy+1),iy+1,igsp) + 
     .                fx0 (ix,iy,1)*tg(ix           ,iy+1,igsp) +
     .                fxp (ix,iy,1)*tg(ixp1(ix,iy+1),iy+1,igsp) +
     .                fxmy(ix,iy,1)*tg(ixm1(ix,iy)  ,iy  ,igsp) +
     .                fxpy(ix,iy,1)*tg(ixp1(ix,iy)  ,iy  ,igsp)
              elseif (isintlog .eq. 1) then
                ty0=exp(fxm (ix,iy,0)*logtg(ixm1(ix,iy)  ,iy  ,igsp) + 
     .                  fx0 (ix,iy,0)*logtg(ix           ,iy  ,igsp) +
     .                  fxp (ix,iy,0)*logtg(ixp1(ix,iy)  ,iy  ,igsp) +
     .                  fxmy(ix,iy,0)*logtg(ixm1(ix,iy+1),iy+1,igsp) +
     .                  fxpy(ix,iy,0)*logtg(ixp1(ix,iy+1),iy+1,igsp) )
                ty1=exp(fxm (ix,iy,1)*logtg(ixm1(ix,iy+1),iy+1,igsp) + 
     .                  fx0 (ix,iy,1)*logtg(ix           ,iy+1,igsp) +
     .                  fxp (ix,iy,1)*logtg(ixp1(ix,iy+1),iy+1,igsp) +
     .                  fxmy(ix,iy,1)*logtg(ixm1(ix,iy)  ,iy  ,igsp) +
     .                  fxpy(ix,iy,1)*logtg(ixp1(ix,iy)  ,iy  ,igsp) )
              endif
              qtgf = cngfy(igsp) * fgtdy(iy)* sy(ix,iy) * 
     .                           ave(gy(ix,iy)/nu1, gy(ix,iy+1)/nu2) *
     .                                            (ty0 - ty1)/mg(igsp)
            endif       # Better interpolation of nuix could be done here
            nconv = 2.0*(ngy0(ix,iy,igsp)*ngy1(ix,iy,igsp)) /
     .                  (ngy0(ix,iy,igsp)+ngy1(ix,iy,igsp)) 
c...   Use upwind for "convective" grad T term if methgy .ne. 2
            if(methgy.ne.2) nconv =
     .                         ngy0(ix,iy,igsp)*0.5*(1+sign(1.,qtgf)) +
     .                         ngy1(ix,iy,igsp)*0.5*(1-sign(1.,qtgf))
            qsh = csh * (ngy0(ix,iy,igsp)-ngy1(ix,iy,igsp)) + qtgf*nconv
            qr = abs(qsh/qfl)
            if(iy.eq.0 .and. iymnbcl.eq.1) then
               qr = gcfacgy*qr
               qtgf = gcfacgy*qtgf
            endif
            if(iy.eq.ny .and. iymxbcl.eq.1) then
               qr = gcfacgy*qr
               qtgf = gcfacgy*qtgf
            endif
            conyg(ix,iy) = csh / (1 + qr**flgamg)**(1/flgamg)
            if (isdifyg_aug .eq. 1) conyg(ix,iy) = csh*(1+qr) #augment diffusion

c...  the temperature gradient term is included in floyg
	    floyg(ix,iy) = qtgf / (1 + qr**flgamg)**(1/flgamg)
c...  now add the convective velocity for the charge-exchange species
         if(igsp .eq. 1) floyg(ix,iy) =  
     .             floyg(ix,iy)+cngfloy(1)*sy(ix,iy)*vy(ix,iy,1)

        end do
      end do
      return
      END SUBROUTINE ng_cf_y_n


      SUBROUTINE ng_fx_nonog_n(ixs, ixe, iys, iye, igsp, methgx, ng,
     .     logng, tg, nuix, nuiz, fngxy)
c     The non-orthogonal x flux fngxy of ineudif = 1 (methgx 6: log,
c     7: inverse, else linear interpolation of the corner cells),
c     limited by flalfgxy except at the plates
c REACH fngxy <- ng x 0:+1 y -1:+1 ; logng x 0:+1 y -1:+1 ; tg x 0:+1 y 0:0 ; nuix x 0:+1 y 0:0 ; nuiz x 0:+1 y 0:0
      implicit none
      use Dim, only: nx, ny, ngsp, nxpt
      use Coefeq, only: lgmax, rld2dxg
      use Comgeo, only: dxnog, gxf, sx, gx
      use Compla, only: mg
      use Comtra, only: flalfgxya, flalfgxy
      use Indices_domain_dcl, only: ixmnbcl, ixmxbcl
      use Noggeo, only: fym, fy0, fyp, fymx, fypx, cosangfx
      use Phyvar, only: ev, rt8opi
      use Selec, only: ixm1, ixp1
      use Share, only: cutlo
      use UEpar, only: temin, qfl
      use Xpoint_indices, only: ixlb, ixrb
      integer, intent(in) :: ixs, ixe, iys, iye, igsp, methgx
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: logng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: tg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuix(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: fngxy(0:nx+1,0:ny+1,1:ngsp)
      integer iy, iy1, ix, ix1, ix2, ix3, ix4, ix5, ix6, jx
      real t0, t1, vtn, vtnp, nu1, nu2, grdnv, difgx2
      logical isxyfl
      real flxlimpl
      logical closed_face
      real ave
      ave(t0,t1) = 2*t0*t1 / (cutlo+t0+t1)
         do iy = iys, iye
            iy1 = max(iy-1,0)
            do ix = ixs, ixe
               ix1 = ixm1(ix,iy)
               ix2 = ixp1(ix,iy)
               ix3 = ixm1(ix,iy1)
               ix4 = ixp1(ix,iy1)
               ix5 = ixm1(ix,iy+1)
               ix6 = ixp1(ix,iy+1) 
	       t0 = max(tg(ix ,iy,igsp),temin*ev)
	       t1 = max(tg(ix2,iy,igsp),temin*ev)
               vtn =  sqrt( t0/mg(igsp) )
               vtnp = sqrt( t1/mg(igsp) )
               nu1 = nuix(ix ,iy,igsp) + vtn/lgmax(igsp)
               nu2 = nuix(ix2,iy,igsp) + vtnp/lgmax(igsp)
ccc            MER: Set flag to apply xy flux limit except at target plates
               isxyfl = .true.
               do jx = 1, nxpt
                  if ( (ix==ixlb(jx).and.ixmnbcl==1) .or.
     .                 (ix==ixrb(jx).and.ixmxbcl==1.and..not.closed_face(ix,iy)) ) isxyfl = .false.
               enddo
               if (methgx .eq. 6) then  # log interpolation
               grdnv =(   ( fym (ix,iy,1)*logng(ix2,iy1 ,igsp) +
     .                      fy0 (ix,iy,1)*logng(ix2,iy  ,igsp) +
     .                      fyp (ix,iy,1)*logng(ix2,iy+1,igsp) + 
     .                      fymx(ix,iy,1)*logng(ix ,iy1 ,igsp) +
     .                      fypx(ix,iy,1)*logng(ix, iy+1,igsp) )
     .                   -( fym (ix,iy,0)*logng(ix ,iy1 ,igsp) +
     .                      fy0 (ix,iy,0)*logng(ix ,iy  ,igsp) +
     .                      fyp (ix,iy,0)*logng(ix ,iy+1,igsp) +
     .                      fymx(ix,iy,0)*logng(ix4,iy1 ,igsp) + 
     .                      fypx(ix,iy,0)*logng(ix6,iy+1,igsp) ) )/ 
     .                                                  dxnog(ix,iy)
               elseif (methgx .eq. 7) then  # inverse interpolation
               grdnv =( 1/(fym (ix,iy,1)/ng(ix2,iy1 ,igsp) + 
     .                     fy0 (ix,iy,1)/ng(ix2,iy  ,igsp) +
     .                     fyp (ix,iy,1)/ng(ix2,iy+1,igsp) + 
     .                     fymx(ix,iy,1)/ng(ix ,iy1 ,igsp) +
     .                     fypx(ix,iy,1)/ng(ix, iy+1,igsp))
     .                - 1/(fym (ix,iy,0)/ng(ix ,iy1 ,igsp) +
     .                     fy0 (ix,iy,0)/ng(ix ,iy  ,igsp) +
     .                     fyp (ix,iy,0)/ng(ix ,iy+1,igsp) +
     .                     fymx(ix,iy,0)/ng(ix4,iy1 ,igsp) + 
     .                     fypx(ix,iy,0)/ng(ix6,iy+1,igsp)) ) / 
     .                                                  dxnog(ix,iy)
               else                   # linear interpolation
               grdnv =( (fym (ix,iy,1)*ng(ix2,iy1 ,igsp) + 
     .                   fy0 (ix,iy,1)*ng(ix2,iy  ,igsp) +
     .                   fyp (ix,iy,1)*ng(ix2,iy+1,igsp) + 
     .                   fymx(ix,iy,1)*ng(ix ,iy1 ,igsp) +
     .                   fypx(ix,iy,1)*ng(ix, iy+1,igsp))
     .                - (fym (ix,iy,0)*ng(ix ,iy1 ,igsp) +
     .                   fy0 (ix,iy,0)*ng(ix ,iy  ,igsp) +
     .                   fyp (ix,iy,0)*ng(ix ,iy+1,igsp) +
     .                   fymx(ix,iy,0)*ng(ix4,iy1 ,igsp) + 
     .                   fypx(ix,iy,0)*ng(ix6,iy+1,igsp)) ) / 
     .                                                  dxnog(ix,iy)
               endif
               difgx2 = ave( tg(ix ,iy,igsp)/nu1,
     .                       tg(ix2,iy,igsp)/nu2 )/mg(igsp)
     .                         + rld2dxg(igsp)**2*(1/gxf(ix,iy)**2)*
     .                           0.5*(nuiz(ix,iy,igsp)+nuiz(ix2,iy,igsp))
              if (methgx .eq. 6) then
               fngxy(ix,iy,igsp) =  exp( 0.5*
     .                     (logng(ix2,iy,igsp)+logng(ix,iy,igsp)) )*
     .                               difgx2*(grdnv/cosangfx(ix,iy) -
     .                     (logng(ix2,iy,igsp) - logng(ix,iy,igsp))*
     .                                 gxf(ix,iy) ) * sx(ix,iy)
              else
               fngxy(ix,iy,igsp) = difgx2*( grdnv/cosangfx(ix,iy) -
     .                             (ng(ix2,iy,igsp) - ng(ix,iy,igsp))*
     .                                 gxf(ix,iy) ) * sx(ix,iy)
              endif
c...  Now flux limit with flalfgxy
               t0 = max(tg(ix,iy,igsp),temin*ev)
               t1 = max(tg(ix2,iy,igsp),temin*ev)
               vtn = sqrt( t0/mg(igsp) )
               vtnp = sqrt( t1/mg(igsp) )
               qfl = flxlimpl(ix,iy,flalfgxya(ix,igsp),flalfgxy(igsp))*sx(ix,iy) * (vtn + vtnp)*rt8opi*
     .           (ng(ix,iy,igsp)*gx(ix,iy) + ng(ix2,iy,igsp)*gx(ix2,iy))
     .                                      / (8*(gx(ix,iy)+gx(ix2,iy)))
ccc   MER NOTE:  no xy flux limit for ix=0 or ix=nx in original code
               if (isxyfl) then
                  fngxy(ix,iy,igsp) = fngxy(ix,iy,igsp) /
     .                           sqrt( 1 + (fngxy(ix,iy,igsp)/qfl)**2 )
               endif
            end do
        end do
      return
      END SUBROUTINE ng_fx_nonog_n


      SUBROUTINE ng_fx_lim(ixs, ixe, iys, iye, igsp, ng, tg, fngxy,
     .     fngx)
c     The total x flux with a non-orthogonal mesh (ineudif 1 and 2):
c     fngx -= fngxy, the flalfgnx limit and the nlimgx pump-out
c     factor
c REACH fngx <- ng x 0:+1 y 0:0 ; tg x 0:+1 y 0:0 ; fngxy x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, ngsp
      use Comgeo, only: sx
      use Compla, only: mg
      use Comtra, only: flalfgnx
      use Phyvar, only: ev, rt8opi
      use Selec, only: ixp1
      use UEpar, only: temin, qfl, nlimgx
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: tg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: fngxy(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: fngx(0:nx+1,0:ny+1,1:ngsp)
      integer iy, ix, ix2
      real t0, t1, vtn, vtnp
            do iy = iys, iye
               do ix = ixs, ixe
                  ix2 = ixp1(ix,iy)
                  fngx(ix,iy,igsp) = fngx(ix,iy,igsp)-fngxy(ix,iy,igsp)
                  t0 = max(tg(ix,iy,igsp),temin*ev)
                  t1 = max(tg(ix2,iy,igsp),temin*ev)
                  vtn = sqrt( t0/mg(igsp) )
                  vtnp = sqrt( t1/mg(igsp) )
                  qfl = flalfgnx * sx(ix,iy)*(vtn + vtnp)*rt8opi*
     .                             (ng(ix,iy,igsp)+ng(ix2,iy,igsp))/16
                  fngx(ix,iy,igsp) = fngx(ix,iy,igsp)/
     .                              sqrt(1 + (fngx(ix,iy,igsp)/qfl)**2)
c ...          adjust fluxes to prevent pumpout
                    fngx(ix,iy,igsp) = fngx(ix,iy,igsp)/( 1 - 2*nlimgx +
     .                          nlimgx*(ng(ix2,iy,igsp)/ng(ix,iy,igsp) +
     .                                  ng(ix,iy,igsp)/ng(ix2,iy,igsp)) )
               enddo
            enddo
      return
      END SUBROUTINE ng_fx_lim


      SUBROUTINE ng_fy_lim(ixs, ixe, iys, iye, igsp, ng, tg, ngy0,
     .     ngy1, fngy)
c     The y flux with a non-orthogonal mesh (ineudif 1 and 2): the
c     nlimgy pump-out factor, then the flalfgny limit
c REACH fngy <- ng x 0:0 y 0:+1 ; tg x 0:0 y 0:+1 ; ngy0 x 0:0 y 0:0 ; ngy1 x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, ngsp
      use Comgeo, only: sy
      use Compla, only: mg
      use Comtra, only: flalfgny
      use Phyvar, only: ev, rt8opi
      use UEpar, only: nlimgy, temin, qfl
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: tg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: ngy0(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: ngy1(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: fngy(0:nx+1,0:ny+1,1:ngsp)
      integer iy, ix
      real t0, t1, vtn, vtnp
            do iy = iys, iye
               do ix = ixs, ixe
                     fngy(ix,iy,igsp) = fngy(ix,iy,igsp)/( 1 - 2*nlimgy +
     .                         nlimgy*(ng(ix,iy+1,igsp)/ng(ix,iy,igsp)+
     .                                 ng(ix,iy,igsp)/ng(ix,iy+1,igsp)) )
	            t0 = max(tg(ix,iy,igsp),temin*ev)
	            t1 = max(tg(ix,iy+1,igsp),temin*ev)
                    vtn = sqrt( t0/mg(igsp) )
                    vtnp = sqrt( t1/mg(igsp) )
                    qfl = flalfgny*sy(ix,iy)*(vtn+vtnp)*rt8opi*
     .                        (ngy0(ix,iy,igsp)+ngy1(ix,iy,igsp))/16
                    fngy(ix,iy,igsp) = fngy(ix,iy,igsp)/
     .                            sqrt(1 + (fngy(ix,iy,igsp)/qfl)**2)
               enddo
            enddo     
      return
      END SUBROUTINE ng_fy_lim


      SUBROUTINE ng_cf_vel_n(ixs, ixe, iys, iye, igsp, ng, up, fngx,
     .     fngy, uug, vyg, vy)
c     The gas velocities of ineudif = 1: uug = fngx/(ng sx) (up of
c     the atoms where 1-rrv <= 1e-4), vyg = fngy/(ng sy), the atoms'
c     vy(,,iigsp) = vyg with isupgon; uug = 0 on a closed cut of a
c     half or slab domain (isfixlb/isfixrb = 2)
c REACH uug <- fngx x 0:0 y 0:0 ; ng x 0:+1 y 0:0 ; up x 0:0 y 0:0
c REACH vyg <- fngy x 0:0 y 0:0 ; ng x 0:0 y 0:+1
c REACH vy <- fngy x 0:0 y 0:0 ; ng x 0:0 y 0:+1
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      use Bcond, only: isfixlb, isfixrb
      use Comgeo, only: rrv, sx, sy
      use Selec, only: ixp1
      use UEpar, only: iigsp, isupgon
      use Xpoint_indices, only: iysptrx2, ixpt2, ixpt1, iysptrx1
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: fngx(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: fngy(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: uug(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: vyg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: vy(0:nx+1,0:ny+1,1:nisp)
      integer iy, ix, ix1
      do iy = iys, iye
         do ix = ixs, ixe
            ix1 = ixp1(ix,iy)
            if (1.-rrv(ix,iy) > 1.e-4) then #combine binormal & par components
              uug(ix,iy,igsp) = fngx(ix,iy,igsp) / (
     .                        0.5*(ng(ix,iy,igsp)+ng(ix1,iy,igsp))
     .                                                      *sx(ix,iy) )
            else   # binormal component negligable small
               uug(ix,iy,igsp) = up(ix,iy,iigsp)
            endif
            vyg(ix,iy,igsp) = fngy(ix,iy,igsp) / (
     .                        0.5*(ng(ix,iy,igsp)+ng(ix,iy+1,igsp))
     .                                                      *sy(ix,iy) )
c --------------- transfer inertial gas velocities to neutral ion species
            if (isupgon(igsp).eq.1) then
               vy(ix,iy,iigsp) = vyg(ix,iy,igsp)
cc               uu(ix,iy,iigsp) = uug(ix,iy,igsp)
            end if
         enddo
cfw ----   If doing only the outer half we want this boundary condition:
         if (iy.le.iysptrx2(1) .and. ixpt2(1).ge.0 .and.
     .       (isfixlb(1).eq.2 .or. (ixpt1(1).lt.0 .and. iysptrx1(1).gt.0)))
     .      uug(ixpt2(1),iy,igsp) = 0
cfw ----   and its mirror on the right (tracker T301); a half slab with a core
cfw ----   closes its cut for every isfix value (tracker T230):
         if (iy.le.iysptrx1(1) .and. ixpt1(1).ge.0 .and.
     .       (isfixrb(1).eq.2 .or. (ixpt2(1).gt.nx .and. iysptrx1(1).gt.0)))
     .      uug(ixpt1(1),iy,igsp) = 0
      enddo
      return
      END SUBROUTINE ng_cf_vel_n


      SUBROUTINE ng_cf_uu_n(ixs, ixe, iys, iye, igsp, uug, uu)
c     The inertial atoms' uu(,,iigsp) = uug (ineudif 1 and 3, isupgon)
c REACH uu <- uug x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      use UEpar, only: iigsp
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: uug(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: uu(0:nx+1,0:ny+1,1:nisp)
      integer iy, ix
         do iy = iys, iye
            do ix = ixs, ixe
               uu(ix,iy,iigsp) = uug(ix,iy,igsp)
            enddo
         enddo
      return
      END SUBROUTINE ng_cf_uu_n


      SUBROUTINE ng_cf_x_pg(ixs, ixe, iys, iye, igsp, methgx, ng, tg,
     .     logtg, pg, nuix, nuiz, uu, up, vygtan, conxg, floxg)
c     The x-face gas coefficients of ineudif = 2 (neudifpg: the
c     pressure pg is differenced): conxg, floxg (thermal force
c     alftng, the background-density flux-limit factor, the CX and
c     elastic ion drag), vygtan; conxg(nx+1,iy) = 0 on each row
c REACH conxg <- ng x 0:+1 y 0:0 ; tg x 0:+1 y 0:0 ; pg x 0:+1 y 0:0 ; nuix x 0:+1 y 0:0 ; nuiz x 0:+1 y 0:0 ; up x 0:0 y 0:0
c REACH conxg <- logtg x 0:+1 y -1:+1 if isnonog == 1
c REACH floxg <- ng x 0:+1 y 0:0 ; tg x 0:+1 y 0:0 ; pg x 0:+1 y 0:0 ; nuix x 0:+1 y 0:0 ; nuiz x 0:+1 y 0:0 ; up x 0:0 y 0:0 ; uu x 0:0 y 0:0
c REACH floxg <- logtg x 0:+1 y -1:+1 if isnonog == 1
c REACH vygtan <- logtg x 0:+1 y -1:+1 ; tg x 0:+1 y 0:0 ; nuix x 0:+1 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp, nxpt, nhsp
      use Coefeq, only: lgmax, cdifg, rld2dxg, alftng, cngflox
      use Coefeq, only: cngniflox
      use Comgeo, only: sx, gx, gxf, rrv, dxnog
      use Compla, only: mg
      use Comtra, only: flalfgxa, flalfgx, isgasdc, difcng, gcfacgx
      use Comtra, only: flgamg, isdifxg_aug
      use Indices_domain_dcl, only: ixmxbcl, ixmnbcl
      use Locflux, only: fgtdx
      use Noggeo, only: fym, fy0, fyp, fymx, fypx, cosangfx
      use Phyvar, only: ev, rt8opi
      use Selec, only: ixp1
      use Share, only: isnonog, islimon, ix_lim, iy_lims, cutlo
      use UEpar, only: temin, cflbg, ngbackg, inflbg, qfl, csh
      use UEpar, only: isupgon, iigsp, qsh, ishymol
      use Xpoint_indices, only: ixrb, ixlb
      integer, intent(in) :: ixs, ixe, iys, iye, igsp, methgx
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: tg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: logtg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: pg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuix(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: uu(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: vygtan(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: conxg(0:nx+1,0:ny+1)
      real, intent(inout) :: floxg(0:nx+1,0:ny+1)
      integer iy, ix, iy1, iy2, ix2, ix4, ix6, jx, ifld
      real ngxface, t0, t1, vtn, vtnp, nu1, nu2, tgf, flalfgx_adj, qtgf, grdnv, nconv, qr
      real flxlimpl
      logical closed_face
      real ave
      ave(t0,t1) = 2*t0*t1 / (cutlo+t0+t1)
      do 888 iy = iys, iye
         do 887 ix = ixs, ixe
            iy1 = max(0,iy-1)
            iy2 = min(ny+1,iy+1)
            ix2 = ixp1(ix,iy)
            ix4 = ixp1(ix,iy1)
            ix6 = ixp1(ix,iy2)
            ngxface = 0.5*(ng(ix,iy,igsp)+ng(ix2,iy,igsp))
            t0 = max(tg(ix,iy,igsp),temin*ev)
            t1 = max(tg(ix2,iy,igsp),temin*ev)
            vtn = sqrt( t0/mg(igsp) )
            vtnp = sqrt( t1/mg(igsp) )
            nu1 = nuix(ix,iy,igsp) + vtn/lgmax(igsp)
            nu2 = nuix(ix2,iy,igsp) + vtnp/lgmax(igsp)
	    tgf = 0.5*(tg(ix,iy,igsp)+tg(ix2,iy,igsp))
            flalfgx_adj = flxlimpl(ix,iy,flalfgxa(ix,igsp),flalfgx(igsp))*( 1. +
     .                    (cflbg*ngbackg(igsp)/ngxface)**inflbg )
            qfl = flalfgx_adj * sx(ix,iy) * (vtn + vtnp)*rt8opi*
     .           (ng(ix,iy,igsp)*gx(ix,iy) + ng(ix2,iy,igsp)*gx(ix2,iy))
     .                                      / (8*(gx(ix,iy)+gx(ix2,iy)))
            csh = (1-isgasdc) * cdifg(igsp) * sx(ix,iy) * gxf(ix,iy) *
     .                (1/mg(igsp))* ave( 1./nu1,1./nu2 ) +
     .              isgasdc * sx(ix,iy) * gxf(ix,iy) * difcng / tgf +
     .                        rld2dxg(igsp)**2*sx(ix,iy)*(1/gxf(ix,iy))*
     .                    0.5*(nuiz(ix,iy,igsp)+nuiz(ix2,iy,igsp))/tgf
            qtgf = alftng * flxlimpl(ix,iy,fgtdx(ix),1.) * sx(ix,iy) *
     .            ave( gx(ix,iy)/nu1 ,gx(ix2,iy)/nu2 )
     .                     * (vtn**2 - vtnp**2)
            if (isupgon(igsp).eq.1) then # only 2->pol project.;up has rest
               csh = csh*(1 - rrv(ix,iy)**2)
               qtgf = qtgf*(1 - rrv(ix,iy)**2)
            endif
            vygtan(ix,iy,igsp) = 0.  # vygtan is grad(T) rad vel on x-face
                                     # vygtan) only from thermal force
            if (isnonog .eq. 1 .and. iy .le. ny) then
                  grdnv =(    ( fym (ix,iy,1)*logtg(ix2,iy1,igsp) +
     .                          fy0 (ix,iy,1)*logtg(ix2,iy ,igsp) +
     .                          fyp (ix,iy,1)*logtg(ix2,iy2,igsp) +
     .                          fymx(ix,iy,1)*logtg(ix ,iy1,igsp) +
     .                          fypx(ix,iy,1)*logtg(ix, iy2,igsp) )
     .                       -( fym (ix,iy,0)*logtg(ix ,iy1,igsp) +
     .                          fy0 (ix,iy,0)*logtg(ix ,iy ,igsp) +
     .                          fyp (ix,iy,0)*logtg(ix ,iy2,igsp) + 
     .                          fymx(ix,iy,0)*logtg(ix4,iy1,igsp) +
     .                          fypx(ix,iy,0)*logtg(ix6,iy2,igsp) ) )/ 
     .                                                      dxnog(ix,iy)
               vygtan(ix,iy,igsp) = exp( 0.5*
     .                     (logtg(ix2,iy,igsp)+logtg(ix,iy,igsp)) )*
     .                      ( alftng / (mg(igsp)*0.5*(nu1+nu2)) ) *
     .                                     ( grdnv/cosangfx(ix,iy) - 
     .                       (logtg(ix2,iy,igsp) - logtg(ix,iy,igsp))
     .                                                 * gxf(ix,iy) ) 
             if (islimon.eq.1.and. ix.eq.ix_lim.and. iy.ge.iy_lims) then
               vygtan(ix,iy,igsp) = 0.
             endif
             if (nxpt==2 .and. ix==ixrb(1)+1 .and. ixmxbcl==1) then
               vygtan(ix,iy,igsp) = 0.
             endif
            endif
c --- In the neutral momentum case we are after the 2-direction flux,
c --- which has no non-orthogonal part.
            qtgf = qtgf - vygtan(ix,iy,igsp)*sx(ix,iy)
            if (isupgon(igsp) .eq. 1) then
              qtgf = qtgf + rrv(ix,iy)*up(ix,iy,iigsp)*sx(ix,iy)
            endif
            nconv = 2.0*(ng(ix,iy,igsp)*ng(ix2,iy,igsp)) /
     .                  (ng(ix,iy,igsp)+ng(ix2,iy,igsp))
c...   Use upwind for "convective" grad T term if methgx .ne. 2
            if(methgx.ne.2) nconv =
     .                         ng(ix ,iy,igsp)*0.5*(1+sign(1.,qtgf)) +
     .                         ng(ix2,iy,igsp)*0.5*(1-sign(1.,qtgf))

            qsh = csh * (pg(ix,iy,igsp)-pg(ix2,iy,igsp)) + qtgf * nconv
            qr = abs(qsh/qfl)
c...  Because guard-cell values may be distorted from B.C., possibly omit terms on
c...  boundary face - shouldnot matter(just set BC) except for guard-cell values
            do jx = 1, nxpt
               if ( (ix==ixlb(jx).and.ixmnbcl==1) .or.
     .              (ix==ixrb(jx).and.ixmxbcl==1.and..not.closed_face(ix,iy)) ) then
                  qr = gcfacgx*qr
                  qtgf = gcfacgx*qtgf
               endif
            enddo
            conxg(ix,iy) = csh / (1 + qr**flgamg)**(1/flgamg)
            if (isdifxg_aug .eq. 1) conxg(ix,iy) = csh*(1+qr) #augment diffusion

c...  themal force temperature gradient term is included in floxg
	    floxg(ix,iy) = (qtgf/tgf) / (1 + qr**flgamg)**(1/flgamg)
c...  now add the ion convective velocity for charge-exchange neutrals
         if(igsp .eq. 1) floxg(ix,iy) = floxg(ix,iy) +
     .                            cngflox(1)*sx(ix,iy)*uu(ix,iy,1)/tgf
c...  For one impurity, add convect vel for elastic scattering with ions
         if(igsp == 2 .and. ishymol == 0) then #Caution; need to weight uu
           do ifld = nhsp+1, nisp
             floxg(ix,iy) = floxg(ix,iy) +
     .                cngniflox(ifld,igsp)*sx(ix,iy)*uu(ix,iy,ifld)/tgf
           enddo
         endif  

  887    continue
         conxg(nx+1,iy) = 0
  888 continue
      return
      END SUBROUTINE ng_cf_x_pg


      SUBROUTINE ng_cf_y_pg(ixs, ixe, iys, iye, igsp, methgy, ng, tg,
     .     logtg, ngy0, ngy1, pgy0, pgy1, nuix, nuiz, vy, conyg, floyg)
c     The y-face gas coefficients of ineudif = 2 (neudifpg): conyg,
c     floyg on the face pressures pgy0/pgy1, flux limited
c REACH conyg <- ng x 0:0 y 0:+1 ; tg x 0:0 y 0:+1 ; ngy0 x 0:0 y 0:0 ; ngy1 x 0:0 y 0:0 ; pgy0 x 0:0 y 0:0 ; pgy1 x 0:0 y 0:0 ; nuix x 0:0 y 0:+1 ; nuiz x 0:0 y 0:+1
c REACH conyg <- tg x -1:+1 y 0:+1 ; logtg x -1:+1 y 0:+1 if isnonog == 1
c REACH floyg <- ng x 0:0 y 0:+1 ; tg x 0:0 y 0:+1 ; ngy0 x 0:0 y 0:0 ; ngy1 x 0:0 y 0:0 ; pgy0 x 0:0 y 0:0 ; pgy1 x 0:0 y 0:0 ; nuix x 0:0 y 0:+1 ; nuiz x 0:0 y 0:+1 ; vy x 0:0 y 0:0
c REACH floyg <- tg x -1:+1 y 0:+1 ; logtg x -1:+1 y 0:+1 if isnonog == 1
      implicit none
      use Dim, only: nx, ny, nisp, ngsp, nhsp
      use Coefeq, only: lgmax, cdifg, rld2dyg, alftng, cngfloy
      use Coefeq, only: cngnifloy
      use Comgeo, only: sy, gy, dynog
      use Compla, only: mg
      use Comtra, only: flalfgya, isgasdc, difcng, gcfacgy, flgamg
      use Comtra, only: isdifyg_aug
      use Indices_domain_dcl, only: iymnbcl, iymxbcl
      use Locflux, only: fgtdy
      use Noggeo, only: fxm, fx0, fxp, fxmy, fxpy
      use Phyvar, only: ev, rt8opi
      use Selec, only: ixm1, ixp1
      use Share, only: isnonog, cutlo
      use UEpar, only: tgmin, cflbg, ngbackg, inflbg, qfl, csh
      use UEpar, only: isintlog, qsh, ishymol
      integer, intent(in) :: ixs, ixe, iys, iye, igsp, methgy
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: tg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: logtg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: ngy0(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: ngy1(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: pgy0(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: pgy1(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuix(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: vy(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: conyg(0:nx+1,0:ny+1)
      real, intent(inout) :: floyg(0:nx+1,0:ny+1)
      integer iy, ix, ifld
      real ngyface, t0, t1, vtn, vtnp, nu1, nu2, tgf, flalfgy_adj, qtgf, ty0, ty1, nconv, qr
      real ave
      ave(t0,t1) = 2*t0*t1 / (cutlo+t0+t1)
      do iy = iys, iye
         do ix = ixs, ixe
            ngyface = 0.5*(ng(ix,iy,igsp)+ng(ix,iy+1,igsp))
	    t0 = max(tg(ix,iy,igsp),tgmin*ev)
	    t1 = max(tg(ix,iy+1,igsp),tgmin*ev)
            vtn = sqrt( t0/mg(igsp) )
            vtnp = sqrt( t1/mg(igsp) )
            nu1 = nuix(ix,iy,igsp) + vtn/lgmax(igsp)
            nu2 = nuix(ix,iy+1,igsp) + vtnp/lgmax(igsp)
	    tgf = 0.5*(tg(ix,iy,igsp)+tg(ix,iy+1,igsp))
            flalfgy_adj = flalfgya(iy,igsp)*( 1. +
     .                   (cflbg*ngbackg(igsp)/ngyface)**inflbg )
            qfl = flalfgy_adj * sy(ix,iy) * (vtn + vtnp)*rt8opi*
     .                              ( ngy0(ix,iy,igsp)*gy(ix,iy) + 
     .                                ngy1(ix,iy,igsp)*gy(ix,iy+1) ) / 
     .                                     (8*(gy(ix,iy)+gy(ix,iy+1)))
            if (iy==0) then  #at bdry, ng ave to avoid ng->0 prob
              qfl = flalfgy_adj * sy(ix,iy) * (vtn + vtnp)*rt8opi*
     .              (ngy0(ix,iy,igsp)+ngy1(ix,iy,igsp)) / 8.
            endif
            csh = (1-isgasdc) * (cdifg(igsp) *sy(ix,iy)/dynog(ix,iy)) *
     .                          (1/mg(igsp))* ave(1./nu1, 1./nu2) +
     .            isgasdc * sy(ix,iy) * difcng /(dynog(ix,iy)*tgf) +
     .                      rld2dyg(igsp)**2*sy(ix,iy)*dynog(ix,iy)*
     .                     0.5*(nuiz(ix,iy,igsp)+nuiz(ix,iy+1,igsp))/tgf

            qtgf = alftng * fgtdy(iy) * sy(ix,iy) * 
     .                            ave(gy(ix,iy)/nu1, gy(ix,iy+1)/nu2)
     .                                      * (vtn**2 - vtnp**2)
            if (isnonog.eq.1 .and. iy.le.ny) then
              if (isintlog .eq. 0 ) then
                ty0 = fxm (ix,iy,0)*tg(ixm1(ix,iy)  ,iy  ,igsp) + 
     .                fx0 (ix,iy,0)*tg(ix           ,iy  ,igsp) +
     .                fxp (ix,iy,0)*tg(ixp1(ix,iy)  ,iy  ,igsp) +
     .                fxmy(ix,iy,0)*tg(ixm1(ix,iy+1),iy+1,igsp) +
     .                fxpy(ix,iy,0)*tg(ixp1(ix,iy+1),iy+1,igsp)
                ty1 = fxm (ix,iy,1)*tg(ixm1(ix,iy+1),iy+1,igsp) + 
     .                fx0 (ix,iy,1)*tg(ix           ,iy+1,igsp) +
     .                fxp (ix,iy,1)*tg(ixp1(ix,iy+1),iy+1,igsp) +
     .                fxmy(ix,iy,1)*tg(ixm1(ix,iy)  ,iy  ,igsp) +
     .                fxpy(ix,iy,1)*tg(ixp1(ix,iy)  ,iy  ,igsp)
              elseif (isintlog .eq. 1) then
                ty0=exp(fxm (ix,iy,0)*logtg(ixm1(ix,iy)  ,iy  ,igsp) + 
     .                  fx0 (ix,iy,0)*logtg(ix           ,iy  ,igsp) +
     .                  fxp (ix,iy,0)*logtg(ixp1(ix,iy)  ,iy  ,igsp) +
     .                  fxmy(ix,iy,0)*logtg(ixm1(ix,iy+1),iy+1,igsp) +
     .                  fxpy(ix,iy,0)*logtg(ixp1(ix,iy+1),iy+1,igsp) )
                ty1=exp(fxm (ix,iy,1)*logtg(ixm1(ix,iy+1),iy+1,igsp) + 
     .                  fx0 (ix,iy,1)*logtg(ix           ,iy+1,igsp) +
     .                  fxp (ix,iy,1)*logtg(ixp1(ix,iy+1),iy+1,igsp) +
     .                  fxmy(ix,iy,1)*logtg(ixm1(ix,iy)  ,iy  ,igsp) +
     .                  fxpy(ix,iy,1)*logtg(ixp1(ix,iy)  ,iy  ,igsp) )
              endif
              qtgf = alftng * fgtdy(iy)* sy(ix,iy) * 
     .                           ave(gy(ix,iy)/nu1, gy(ix,iy+1)/nu2) *
     .                                            (ty0 - ty1)/mg(igsp)
            endif       # Better interpolation of nuix could be done here
            nconv = 2.0*(ngy0(ix,iy,igsp)*ngy1(ix,iy,igsp)) /
     .                  (ngy0(ix,iy,igsp)+ngy1(ix,iy,igsp)) 
c...   Use upwind for "convective" grad T term if methgy .ne. 2
            if(methgy.ne.2) nconv =
     .                         ngy0(ix,iy,igsp)*0.5*(1+sign(1.,qtgf)) +
     .                         ngy1(ix,iy,igsp)*0.5*(1-sign(1.,qtgf))
            qsh = csh * (pgy0(ix,iy,igsp)-pgy1(ix,iy,igsp)) + qtgf*nconv
            qr = abs(qsh/qfl)
            if(iy.eq.0 .and. iymnbcl.eq.1) then
               qr = gcfacgy*qr
               qtgf = gcfacgy*qtgf
            endif
            if(iy.eq.ny .and. iymxbcl.eq.1) then
               qr = gcfacgy*qr
               qtgf = gcfacgy*qtgf
            endif
            conyg(ix,iy) = csh / (1 + qr**flgamg)**(1/flgamg)
            if (isdifyg_aug .eq. 1) conyg(ix,iy) = csh*(1+qr) #augment diffusion

c...  thermal force temperature gradient term is included in floyg
	    floyg(ix,iy) = (qtgf/tgf) / (1 + qr**flgamg)**(1/flgamg)
c...  now add ion convective velocity for the charge-exchange species
         if(igsp .eq. 1) floyg(ix,iy) = floyg(ix,iy) +
     .                            cngfloy(1)*sy(ix,iy)*vy(ix,iy,1)/tgf
c...  For impurities, add convect vel for elastic scattering with ions
         if(igsp == 2 .and. ishymol == 0) then #Caution; need to weight uu 
           do ifld = nhsp+1, nisp
             floyg(ix,iy) = floyg(ix,iy) +
     .                cngnifloy(ifld,igsp)*sy(ix,iy)*vy(ix,iy,ifld)/tgf
           enddo
         endif
        end do
      end do
      return
      END SUBROUTINE ng_cf_y_pg


      SUBROUTINE ng_fx_nonog_pg(ixs, ixe, iys, iye, igsp, methgx, ng,
     .     pg, logpg, tg, nuix, nuiz, fngxy)
c     The non-orthogonal x flux fngxy of ineudif = 2 on the corner
c     pressures (methgx 6: log, 7: inverse, else linear), limited
c     by flalfgxy except at the plates
c REACH fngxy <- pg x 0:+1 y -1:+1 ; logpg x 0:+1 y -1:+1 ; ng x 0:+1 y 0:0 ; tg x 0:+1 y 0:0 ; nuix x 0:+1 y 0:0 ; nuiz x 0:+1 y 0:0
      implicit none
      use Dim, only: nx, ny, ngsp, nxpt
      use Coefeq, only: lgmax, rld2dxg
      use Comgeo, only: dxnog, gxf, sx, gx
      use Compla, only: mg
      use Comtra, only: flalfgxya, flalfgxy
      use Indices_domain_dcl, only: ixmnbcl, ixmxbcl
      use Noggeo, only: fym, fy0, fyp, fymx, fypx, cosangfx
      use Phyvar, only: ev, rt8opi
      use Selec, only: ixm1, ixp1
      use Share, only: cutlo
      use UEpar, only: temin, cflbg, ngbackg, inflbg, qfl
      use Xpoint_indices, only: ixlb, ixrb
      integer, intent(in) :: ixs, ixe, iys, iye, igsp, methgx
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: pg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: logpg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: tg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuix(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: fngxy(0:nx+1,0:ny+1,1:ngsp)
      integer iy, iy1, ix, ix1, ix2, ix3, ix4, ix5, ix6, jx
      real t0, t1, vtn, vtnp, nu1, nu2, grdnv, difgx2, ngxface, flalfgxy_adj
      logical isxyfl
      real flxlimpl
      logical closed_face
      real ave
      ave(t0,t1) = 2*t0*t1 / (cutlo+t0+t1)
         do iy = iys, iye
            iy1 = max(iy-1,0)
            do ix = ixs, ixe
               ix1 = ixm1(ix,iy)
               ix2 = ixp1(ix,iy)
               ix3 = ixm1(ix,iy1)
               ix4 = ixp1(ix,iy1)
               ix5 = ixm1(ix,iy+1)
               ix6 = ixp1(ix,iy+1) 
	       t0 = max(tg(ix ,iy,igsp),temin*ev)
	       t1 = max(tg(ix2,iy,igsp),temin*ev)
               vtn =  sqrt( t0/mg(igsp) )
               vtnp = sqrt( t1/mg(igsp) )
               nu1 = nuix(ix ,iy,igsp) + vtn/lgmax(igsp)
               nu2 = nuix(ix2,iy,igsp) + vtnp/lgmax(igsp)
ccc            MER: Set flag to apply xy flux limit except at target plates
               isxyfl = .true.
               do jx = 1, nxpt
                 if( (ix==ixlb(jx).and.ixmnbcl==1) .or.
     .               (ix==ixrb(jx).and.ixmxbcl==1.and..not.closed_face(ix,iy)) ) isxyfl = .false.
               enddo
               if (methgx .eq. 6) then  # log interpolation
               grdnv =(   ( fym (ix,iy,1)*logpg(ix2,iy1 ,igsp) + 
     .                      fy0 (ix,iy,1)*logpg(ix2,iy  ,igsp) +
     .                      fyp (ix,iy,1)*logpg(ix2,iy+1,igsp) + 
     .                      fymx(ix,iy,1)*logpg(ix ,iy1 ,igsp) +
     .                      fypx(ix,iy,1)*logpg(ix, iy+1,igsp) )
     .                   -( fym (ix,iy,0)*logpg(ix ,iy1 ,igsp) +
     .                      fy0 (ix,iy,0)*logpg(ix ,iy  ,igsp) +
     .                      fyp (ix,iy,0)*logpg(ix ,iy+1,igsp) +
     .                      fymx(ix,iy,0)*logpg(ix4,iy1 ,igsp) + 
     .                      fypx(ix,iy,0)*logpg(ix6,iy+1,igsp) ) )/ 
     .                                                  dxnog(ix,iy)
               elseif (methgx .eq. 7) then # inverse interpolation
               grdnv =( 1/(fym (ix,iy,1)/pg(ix2,iy1 ,igsp) + 
     .                     fy0 (ix,iy,1)/pg(ix2,iy  ,igsp) +
     .                     fyp (ix,iy,1)/pg(ix2,iy+1,igsp) + 
     .                     fymx(ix,iy,1)/pg(ix ,iy1 ,igsp) +
     .                     fypx(ix,iy,1)/pg(ix, iy+1,igsp))
     .                - 1/(fym (ix,iy,0)/pg(ix ,iy1 ,igsp) +
     .                     fy0 (ix,iy,0)/pg(ix ,iy  ,igsp) +
     .                     fyp (ix,iy,0)/pg(ix ,iy+1,igsp) +
     .                     fymx(ix,iy,0)/pg(ix4,iy1 ,igsp) + 
     .                     fypx(ix,iy,0)/pg(ix6,iy+1,igsp)) ) / 
     .                                                  dxnog(ix,iy)
               else                   # linear interpolation
               grdnv =( (fym (ix,iy,1)*pg(ix2,iy1 ,igsp) + 
     .                   fy0 (ix,iy,1)*pg(ix2,iy  ,igsp) +
     .                   fyp (ix,iy,1)*pg(ix2,iy+1,igsp) + 
     .                   fymx(ix,iy,1)*pg(ix ,iy1 ,igsp) +
     .                   fypx(ix,iy,1)*pg(ix, iy+1,igsp))
     .                - (fym (ix,iy,0)*pg(ix ,iy1 ,igsp) +
     .                   fy0 (ix,iy,0)*pg(ix ,iy  ,igsp) +
     .                   fyp (ix,iy,0)*pg(ix ,iy+1,igsp) +
     .                   fymx(ix,iy,0)*pg(ix4,iy1 ,igsp) + 
     .                   fypx(ix,iy,0)*pg(ix6,iy+1,igsp)) ) / 
     .                                                  dxnog(ix,iy)
               endif
               difgx2 = ave( 1./nu1,
     .                       1./nu2 )/mg(igsp)
     .                         + rld2dxg(igsp)**2*(1/gxf(ix,iy)**2)*
     .                           0.5*(nuiz(ix,iy,igsp)+nuiz(ix2,iy,igsp))
              if (methgx .eq. 6) then
               fngxy(ix,iy,igsp) =  exp( 0.5*
     .                     (logpg(ix2,iy,igsp)+logpg(ix,iy,igsp)) )*
     .                               difgx2*(grdnv/cosangfx(ix,iy) -
     .                     (logpg(ix2,iy,igsp) - logpg(ix,iy,igsp))*
     .                                 gxf(ix,iy) ) * sx(ix,iy)
              else
               fngxy(ix,iy,igsp) = difgx2*(grdnv/cosangfx(ix,iy) -
     .                             (pg(ix2,iy,igsp) - pg(ix,iy,igsp))*
     .                                 gxf(ix,iy) ) * sx(ix,iy)
              endif
c...  Now flux limit with flalfgxy
               ngxface = 0.5*(ng(ix,iy,igsp)+ng(ix2,iy,igsp))
               t0 = max(tg(ix,iy,igsp),temin*ev)
               t1 = max(tg(ix2,iy,igsp),temin*ev)
               vtn = sqrt( t0/mg(igsp) )
               vtnp = sqrt( t1/mg(igsp) )
               flalfgxy_adj = flxlimpl(ix,iy,flalfgxya(ix,igsp),flalfgxy(igsp))*( 1. +
     .                     (cflbg*ngbackg(igsp)/ngxface)**inflbg )
               qfl = flalfgxy_adj*sx(ix,iy) * (vtn + vtnp)*rt8opi*
     .           (ng(ix,iy,igsp)*gx(ix,iy) + ng(ix2,iy,igsp)*gx(ix2,iy))
     .                                      / (8*(gx(ix,iy)+gx(ix2,iy)))
ccc   MER NOTE:  no xy flux limit for ix=0 or ix=nx in original code
               if (isxyfl) then
                  fngxy(ix,iy,igsp) = fngxy(ix,iy,igsp) /
     .                           sqrt( 1 + (fngxy(ix,iy,igsp)/qfl)**2 )
               endif
            end do
        end do
      return
      END SUBROUTINE ng_fx_nonog_pg


      SUBROUTINE ng_fy_4ord(ixs, ixe, iys, iye, igsp, ng, fngy4ord,
     .     fngy)
c     The 4th-order radial gas diffusion flux fngy4ord (difgy4order),
c     added to fngy (ineudif = 2)
c REACH fngy4ord <- ng x 0:0 y -1:+2
c REACH fngy <- ng x 0:0 y -1:+2
      implicit none
      use Dim, only: nx, ny, ngsp
      use Comgeo, only: gyf, gy, sy
      use Comtra, only: difgy4order
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: fngy4ord(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: fngy(0:nx+1,0:ny+1,1:ngsp)
      integer iy, iym1, iyp1, iyp2, ix
      real dndym1, dndy0, dndyp1, d2ndy20, d2ndy2p1, d3ndy3
          do iy = iys, iye
            iym1 = max(iy-1,0)
            iyp1 = min(iy+1,ny+1)
            iyp2 = min(iy+2,ny+1)
            do ix = ixs, ixe
              dndym1 = (ng(ix,iy,igsp)-ng(ix,iym1,igsp))*gyf(ix,iym1)
              dndy0 = (ng(ix,iyp1,igsp)-ng(ix,iy,igsp))*gyf(ix,iy)
              dndyp1 = (ng(ix,iyp2,igsp)-ng(ix,iyp1,igsp))*gyf(ix,iyp1)
              d2ndy20 = (dndy0 - dndym1)*gy(ix,iy)
              d2ndy2p1 = (dndyp1 - dndy0)*gy(ix,iyp1)
              d3ndy3 = (d2ndy2p1 - d2ndy20)*gyf(ix,iy)
              fngy4ord(ix,iy,igsp) = difgy4order(igsp)*d3ndy3*sy(ix,iy)/
     .                                                  gyf(ix,iy)**2
              fngy(ix,iy,igsp) = fngy(ix,iy,igsp) + fngy4ord(ix,iy,igsp)
            enddo
          enddo
      return
      END SUBROUTINE ng_fy_4ord


      SUBROUTINE ng_fx_4ord(ixs, ixe, iys, iye, igsp, ng, fngx4ord,
     .     fngx)
c     The 4th-order poloidal gas diffusion flux fngx4ord
c     (difgx4order), along the field line through ixm1/ixp1, added
c     to fngx (ineudif = 2)
c REACH fngx4ord <- ng x -1:+2 y 0:0
c REACH fngx <- ng x -1:+2 y 0:0
      implicit none
      use Dim, only: nx, ny, ngsp
      use Comgeo, only: gxf, gx, sx
      use Comtra, only: difgx4order
      use Selec, only: ixm1, ixp1
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: fngx4ord(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: fngx(0:nx+1,0:ny+1,1:ngsp)
      integer ix, iy, ixm1b, ixp1b, ixp2b
      real dndxm1, dndx0, dndxp1, d2ndx20, d2ndx2p1, d3ndx3
          do ix = ixs, ixe
            do iy = iys, iye
              ixm1b = ixm1(ix,iy)
              ixp1b = ixp1(ix,iy)
              ixp2b = ixp1(ixp1b,iy)
              dndxm1 = (ng(ix,iy,igsp)-ng(ixm1b,iy,igsp))*gxf(ixm1b,iy)
              dndx0 = (ng(ixp1b,iy,igsp)-ng(ix,iy,igsp))*gxf(ix,iy)
              dndxp1 = (ng(ixp2b,iy,igsp)-ng(ixp1b,iy,igsp))*gxf(ixp1b,iy)
              d2ndx20 = (dndx0 - dndxm1)*gx(ix,iy)
              d2ndx2p1 = (dndxp1 - dndx0)*gx(ixp1b,iy)
              d3ndx3 = (d2ndx2p1 - d2ndx20)*gxf(ix,iy)
              fngx4ord(ix,iy,igsp) = difgx4order(igsp)*d3ndx3*sx(ix,iy)/
     .                                                  gxf(ix,iy)**2
              fngx(ix,iy,igsp) = fngx(ix,iy,igsp) + fngx4ord(ix,iy,igsp)
            enddo
          enddo
      return
      END SUBROUTINE ng_fx_4ord


      SUBROUTINE ng_cf_vel_pg(ixs, ixe, iys, iye, igsp, ng, up, fngx,
     .     fngy, fngxy, uug, uuxg, vyg, vy)
c     The gas velocities of ineudif = 2: uug, uuxg (without the
c     non-orthogonal part), vyg, the atoms' vy(,,iigsp); uug = 0 on
c     a closed cut of a half or slab domain
c REACH uug <- fngx x 0:0 y 0:0 ; ng x 0:+1 y 0:0 ; up x 0:0 y 0:0
c REACH uuxg <- fngx x 0:0 y 0:0 ; fngxy x 0:0 y 0:0 ; ng x 0:+1 y 0:0
c REACH vyg <- fngy x 0:0 y 0:0 ; ng x 0:0 y 0:+1
c REACH vy <- fngy x 0:0 y 0:0 ; ng x 0:0 y 0:+1
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      use Bcond, only: isfixlb, isfixrb
      use Comgeo, only: rrv, sx, sy
      use Selec, only: ixp1
      use UEpar, only: isupgon, iigsp
      use Xpoint_indices, only: iysptrx2, ixpt2, ixpt1, iysptrx1
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: fngx(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: fngy(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: fngxy(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: uug(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: uuxg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: vyg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: vy(0:nx+1,0:ny+1,1:nisp)
      integer iy, ix, ix1
      do iy = iys, iye
        do ix = ixs, ixe
          ix1 = ixp1(ix,iy)
          if (1.-rrv(ix,iy) > 1.e-4 .or. isupgon(igsp)==0) then 
                           #combine binormal/par comps or x only diffusive
             uug(ix,iy,igsp) = fngx(ix,iy,igsp) / (
     .                      0.5*(ng(ix,iy,igsp)+ng(ix1,iy,igsp))
     .                                                    *sx(ix,iy) )
c ...    remove nonorthogonal vy component from uug for seic contrib
             uuxg(ix,iy,igsp) = (fngx(ix,iy,igsp)+fngxy(ix,iy,igsp))/ (
     .                      0.5*(ng(ix,iy,igsp)+ng(ix1,iy,igsp))
     .                                                    *sx(ix,iy) )
          else   # binormal component negligable small
             uug(ix,iy,igsp) = up(ix,iy,iigsp)
          endif
          vyg(ix,iy,igsp) = fngy(ix,iy,igsp) / (
     .                      0.5*(ng(ix,iy,igsp)+ng(ix,iy+1,igsp))
     .                                                      *sy(ix,iy) )
c --------------- transfer inertial gas velocities to neutral ion species
          if (isupgon(igsp).eq.1) then
             vy(ix,iy,iigsp) = vyg(ix,iy,igsp)
          endif
        enddo
cfw ----   If doing only the outer half we want this boundary condition:
        if (iy.le.iysptrx2(1) .and. ixpt2(1).ge.0 .and.
     .      (isfixlb(1).eq.2 .or. (ixpt1(1).lt.0 .and. iysptrx1(1).gt.0)))
     .     uug(ixpt2(1),iy,igsp) = 0
cfw ----   and its mirror on the right (tracker T301); a half slab with a core
cfw ----   closes its cut for every isfix value (tracker T230):
        if (iy.le.iysptrx1(1) .and. ixpt1(1).ge.0 .and.
     .      (isfixrb(1).eq.2 .or. (ixpt2(1).gt.nx .and. iysptrx1(1).gt.0)))
     .     uug(ixpt1(1),iy,igsp) = 0
      enddo
      return
      END SUBROUTINE ng_cf_vel_pg


      SUBROUTINE ng_cf_uu_pg(ixs, ixe, iys, iye, igsp, uug, uuxg, up,
     .     uu, v2)
c     The inertial atoms' uu(,,iigsp) = uug and their 2-direction
c     velocity v2(,,iigsp) from uuxg (ineudif = 2, isupgon)
c REACH uu <- uug x 0:0 y 0:0
c REACH v2 <- uuxg x 0:0 y 0:0 ; up x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      use Bfield, only: rbfbt
      use Comgeo, only: rrv
      use Selec, only: ixp1
      use UEpar, only: iigsp
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: uug(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: uuxg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: uu(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: v2(0:nx+1,0:ny+1,1:nisp)
      integer iy, ix
         do iy = iys, iye
            do ix = ixs, ixe
               uu(ix,iy,iigsp) = uug(ix,iy,igsp)
               v2(ix,iy,iigsp) = ( uuxg(ix,iy,igsp) 
     .                            - up(ix,iy,iigsp)*rrv(ix,iy) )
     .                       /(rbfbt(ix,iy) + rbfbt(ixp1(ix,iy),iy))*2.
            enddo
         enddo
      return
      END SUBROUTINE ng_cf_uu_pg


      SUBROUTINE ng_cf_x_log(ixs, ixe, iys, iye, igsp, tg, logtg, lng,
     .     nuix, nuiz, uu, up, vygtan, conxg, floxg)
c     The x-face gas coefficients of ineudif = 3 (neudifl: log(ng)
c     is differenced): conxg, floxg (divided by the face lng),
c     vygtan; conxg(nx+1,iy) = 0 on each row
c REACH conxg <- lng x 0:+1 y 0:0 ; tg x 0:+1 y 0:0 ; nuix x 0:+1 y 0:0 ; nuiz x 0:+1 y 0:0 ; up x 0:0 y 0:0
c REACH conxg <- logtg x 0:+1 y -1:+1 if isnonog == 1
c REACH floxg <- lng x 0:+1 y 0:0 ; tg x 0:+1 y 0:0 ; nuix x 0:+1 y 0:0 ; nuiz x 0:+1 y 0:0 ; up x 0:0 y 0:0 ; uu x 0:0 y 0:0
c REACH floxg <- logtg x 0:+1 y -1:+1 if isnonog == 1
c REACH vygtan <- logtg x 0:+1 y -1:+1 ; nuix x 0:+1 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp, nxpt
      use Coefeq, only: cdifg, rld2dxg, cngfx, cngflox
      use Comgeo, only: sx, gxf, gx, rrv, dxnog
      use Compla, only: mg
      use Comtra, only: flalfgxa, flalfgx, isgasdc, difcng, gcfacgx
      use Comtra, only: flgamg, isdifxg_aug
      use Indices_domain_dcl, only: ixmnbcl, ixmxbcl
      use Locflux, only: fgtdx
      use Noggeo, only: fym, fy0, fyp, fymx, fypx, cosangfx
      use Phyvar, only: ev, rt8opi
      use Selec, only: ixp1, stretcx
      use Share, only: isnonog, islimon, ix_lim, iy_lims, cutlo
      use UEpar, only: temin, qfl, csh, isupgon, iigsp, qsh
      use Xpoint_indices, only: ixrb, ixlb
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: tg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: logtg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: lng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuix(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: uu(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: vygtan(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: conxg(0:nx+1,0:ny+1)
      real, intent(inout) :: floxg(0:nx+1,0:ny+1)
      integer iy, ix, iy1, iy2, ix2, ix4, ix6, jx
      real t0, t1, vtn, vtnp, qtgf, grdnv, qr
      real flxlimpl
      logical closed_face
      real ave
      ave(t0,t1) = 2*t0*t1 / (cutlo+t0+t1)
      do iy = iys, iye
         do ix = ixs, ixe
            iy1 = max(0,iy-1)
            iy2 = min(ny+1,iy+1)
            ix2 = ixp1(ix,iy)
            ix4 = ixp1(ix,iy1)
            ix6 = ixp1(ix,iy2)
            t0 = max(tg(ix,iy,igsp),temin*ev)
            t1 = max(tg(ix2,iy,igsp),temin*ev)
            vtn = sqrt( t0/mg(igsp) )
            vtnp = sqrt( t1/mg(igsp) )
            qfl = flxlimpl(ix,iy,flalfgxa(ix,igsp),flalfgx(igsp)) * sx(ix,iy) * (vtn + vtnp)*rt8opi/8
            csh = (1-isgasdc) * cdifg(igsp) * sx(ix,iy) * gxf(ix,iy) *
     .                ave( stretcx(ix,iy)*vtn**2/nuix(ix,iy,igsp),
     .                     stretcx(ix2,iy)*vtnp**2/nuix(ix2,iy,igsp) ) +
     .              isgasdc * sx(ix,iy) * gxf(ix,iy) * difcng +
     .                        rld2dxg(igsp)**2*sx(ix,iy)*(1/gxf(ix,iy))*
     .                          0.5*(nuiz(ix,iy,igsp)+nuiz(ix2,iy,igsp))
            qtgf = cngfx(igsp) * flxlimpl(ix,iy,fgtdx(ix),1.) * sx(ix,iy) *
     .            ave( stretcx(ix,iy)*gx(ix,iy)/nuix(ix,iy,igsp) ,
     .                 stretcx(ix2,iy)*gx(ix2,iy)/nuix(ix2,iy,igsp) )
     .                     * (vtn**2 - vtnp**2)
            if (isupgon(igsp).eq.1) then # only 2->pol project.;up has rest
               csh = csh*(1 - rrv(ix,iy)**2)
               qtgf = qtgf*(1 - rrv(ix,iy)**2)
            endif
            vygtan(ix,iy,igsp) = 0.  # vygtan is grad(T) rad vel on x-face
            if (isnonog .eq. 1 .and. iy .le. ny) then
                  grdnv =(    ( fym (ix,iy,1)*logtg(ix2,iy1,igsp) +
     .                          fy0 (ix,iy,1)*logtg(ix2,iy ,igsp) +
     .                          fyp (ix,iy,1)*logtg(ix2,iy2,igsp) +
     .                          fymx(ix,iy,1)*logtg(ix ,iy1,igsp) +
     .                          fypx(ix,iy,1)*logtg(ix, iy2,igsp) )
     .                       -( fym (ix,iy,0)*logtg(ix ,iy1,igsp) +
     .                          fy0 (ix,iy,0)*logtg(ix ,iy ,igsp) +
     .                          fyp (ix,iy,0)*logtg(ix ,iy2,igsp) + 
     .                          fymx(ix,iy,0)*logtg(ix4,iy1,igsp) +
     .                          fypx(ix,iy,0)*logtg(ix6,iy2,igsp) ) )/ 
     .                                                      dxnog(ix,iy)
               vygtan(ix,iy,igsp) = exp( 0.5*
     .                     (logtg(ix2,iy,igsp)+logtg(ix,iy,igsp)) )*
     .                                  ( cngfx(igsp) / (mg(igsp)*0.5*
     .                         (nuix(ix,iy,igsp)+nuix(ix2,iy,igsp))) ) *
     .                             ( grdnv/cosangfx(ix,iy) - 
     .                       (logtg(ix2,iy,igsp) - logtg(ix,iy,igsp))
     .                                                 * gxf(ix,iy) ) 
               if (islimon.eq.1.and. ix.eq.ix_lim.and. iy.ge.iy_lims) then
                  vygtan(ix,iy,igsp) = 0.
               endif
               if (nxpt==2 .and. ix==ixrb(1)+1) then
                  vygtan(ix,iy,igsp) = 0.
               endif
            endif
c --- In the neutral momentum case we are after the 2-direction flux,
c --- which has no non-orthogonal part.
            qtgf = qtgf - vygtan(ix,iy,igsp)*sx(ix,iy)
            if (isupgon(igsp) .eq. 1) then
              qtgf = qtgf + rrv(ix,iy)*up(ix,iy,iigsp)*sx(ix,iy)
            endif
            qsh = csh * (lng(ix,iy,igsp)-lng(ix2,iy,igsp)) + qtgf
            qr = abs(qsh/qfl)
c...  Because guard-cell values may be distorted from B.C., possibly omit terms on
c...  boundary face - shouldnt matter(just set BC) except for guard-cell values
            do jx = 1, nxpt
               if ( (ix==ixlb(jx).and.ixmnbcl==1) .or.
     .              (ix==ixrb(jx).and.ixmxbcl==1.and..not.closed_face(ix,iy)) ) then
                  qr = gcfacgx*qr
                  qtgf = gcfacgx*qtgf
               endif
            enddo
            conxg(ix,iy) = csh / (1 + qr**flgamg)**(1/flgamg)
            if (isdifxg_aug .eq. 1) conxg(ix,iy) = csh*(1+qr) #augment diffusion

c...  the temperature gradient term is included in floxg
            floxg(ix,iy) = qtgf / (1 + qr**flgamg)**(1/flgamg)
c...  now add the convective velocity for charge-exchange neutrals
         if(igsp .eq. 1) floxg(ix,iy) = 
     .              floxg(ix,iy) + cngflox(1)*sx(ix,iy)*uu(ix,iy,1)
         floxg(ix,iy) = floxg(ix,iy)*2/(lng(ix,iy,igsp)+lng(ix2,iy,igsp))

        end do
         conxg(nx+1,iy) = 0
      end do
      return
      END SUBROUTINE ng_cf_x_log


      SUBROUTINE ng_cf_y_log(ixs, ixe, iys, iye, igsp, methgy, tg,
     .     logtg, lng, ngy0, ngy1, nuix, nuiz, vy, conyg, floyg)
c     The y-face gas coefficients of ineudif = 3 (neudifl): conyg,
c     floyg (divided by the face lng); the nconv computed from
c     ngy0/ngy1 is not used (as today)
c REACH conyg <- lng x 0:0 y 0:+1 ; tg x 0:0 y 0:+1 ; nuix x 0:0 y 0:+1 ; nuiz x 0:0 y 0:+1 ; ngy0 x 0:0 y 0:0 ; ngy1 x 0:0 y 0:0
c REACH conyg <- tg x -1:+1 y 0:+1 ; logtg x -1:+1 y 0:+1 if isnonog == 1
c REACH floyg <- lng x 0:0 y 0:+1 ; tg x 0:0 y 0:+1 ; nuix x 0:0 y 0:+1 ; nuiz x 0:0 y 0:+1 ; vy x 0:0 y 0:0
c REACH floyg <- tg x -1:+1 y 0:+1 ; logtg x -1:+1 y 0:+1 if isnonog == 1
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      use Coefeq, only: cdifg, rld2dyg, cngfy, cngfloy
      use Comgeo, only: sy, dynog, gy
      use Compla, only: mg
      use Comtra, only: flalfgya, isgasdc, difcng, gcfacgy, flgamg
      use Comtra, only: isdifyg_aug
      use Indices_domain_dcl, only: iymnbcl, iymxbcl
      use Locflux, only: fgtdy
      use Noggeo, only: fxm, fx0, fxp, fxmy, fxpy
      use Phyvar, only: ev, rt8opi
      use Selec, only: ixm1, ixp1
      use Share, only: isnonog, cutlo
      use UEpar, only: temin, qfl, csh, isintlog, qsh
      integer, intent(in) :: ixs, ixe, iys, iye, igsp, methgy
      real, intent(in) :: tg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: logtg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: lng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: ngy0(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: ngy1(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuix(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: vy(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: conyg(0:nx+1,0:ny+1)
      real, intent(inout) :: floyg(0:nx+1,0:ny+1)
      integer iy, ix
      real t0, t1, vtn, vtnp, qtgf, ty0, ty1, nconv, qr
      real ave
      ave(t0,t1) = 2*t0*t1 / (cutlo+t0+t1)
      do iy = iys, iye
         do ix = ixs, ixe
	    t0 = max(tg(ix,iy,igsp),temin*ev)
	    t1 = max(tg(ix,iy+1,igsp),temin*ev)
            vtn = sqrt( t0/mg(igsp) )
            vtnp = sqrt( t1/mg(igsp) )
            qfl = flalfgya(iy,igsp) * sy(ix,iy) * (vtn + vtnp)*rt8opi/8
            csh = (1-isgasdc) * (cdifg(igsp) *sy(ix,iy)/dynog(ix,iy)) *
     .                            ave( vtn**2/nuix(ix,iy,igsp) ,
     .                                 vtnp**2/nuix(ix,iy+1,igsp) ) +
     .            isgasdc * sy(ix,iy) * difcng / dynog(ix,iy) +
     .                      rld2dyg(igsp)**2*sy(ix,iy)*dynog(ix,iy)*
     .                       0.5*(nuiz(ix,iy,igsp)+nuiz(ix,iy+1,igsp))
c               csh = sy(ix,iy) * gyf(ix,iy) * ( (vtn**2+vtnp**2)/
c     .                 (nuix(ix,iy,igsp)+nuix(ix,iy+1,igsp)) )
            qtgf = cngfy(igsp) * fgtdy(iy) * sy(ix,iy) * 
     .                     ave( gy(ix,iy)/nuix(ix,iy,igsp) ,
     .                          gy(ix,iy+1)/nuix(ix,iy+1,igsp) )
     .                    * (vtn**2 - vtnp**2)
            if (isnonog.eq.1 .and. iy.le.ny) then
              if (isintlog .eq. 0 ) then
                ty0 = fxm (ix,iy,0)*tg(ixm1(ix,iy)  ,iy  ,igsp) + 
     .                fx0 (ix,iy,0)*tg(ix           ,iy  ,igsp) +
     .                fxp (ix,iy,0)*tg(ixp1(ix,iy)  ,iy  ,igsp) +
     .                fxmy(ix,iy,0)*tg(ixm1(ix,iy+1),iy+1,igsp) +
     .                fxpy(ix,iy,0)*tg(ixp1(ix,iy+1),iy+1,igsp)
                ty1 = fxm (ix,iy,1)*tg(ixm1(ix,iy+1),iy+1,igsp) + 
     .                fx0 (ix,iy,1)*tg(ix           ,iy+1,igsp) +
     .                fxp (ix,iy,1)*tg(ixp1(ix,iy+1),iy+1,igsp) +
     .                fxmy(ix,iy,1)*tg(ixm1(ix,iy)  ,iy  ,igsp) +
     .                fxpy(ix,iy,1)*tg(ixp1(ix,iy)  ,iy  ,igsp)
              elseif (isintlog .eq. 1) then
                ty0=exp(fxm (ix,iy,0)*logtg(ixm1(ix,iy)  ,iy  ,igsp) + 
     .                  fx0 (ix,iy,0)*logtg(ix           ,iy  ,igsp) +
     .                  fxp (ix,iy,0)*logtg(ixp1(ix,iy)  ,iy  ,igsp) +
     .                  fxmy(ix,iy,0)*logtg(ixm1(ix,iy+1),iy+1,igsp) +
     .                  fxpy(ix,iy,0)*logtg(ixp1(ix,iy+1),iy+1,igsp) )
                ty1=exp(fxm (ix,iy,1)*logtg(ixm1(ix,iy+1),iy+1,igsp) + 
     .                  fx0 (ix,iy,1)*logtg(ix           ,iy+1,igsp) +
     .                  fxp (ix,iy,1)*logtg(ixp1(ix,iy+1),iy+1,igsp) +
     .                  fxmy(ix,iy,1)*logtg(ixm1(ix,iy)  ,iy  ,igsp) +
     .                  fxpy(ix,iy,1)*logtg(ixp1(ix,iy)  ,iy  ,igsp) )
              endif
              qtgf = cngfy(igsp) * fgtdy(iy) * sy(ix,iy) * 
     .                      ave( gy(ix,iy)/nuix(ix,iy,igsp) ,
     .                           gy(ix,iy+1)/nuix(ix,iy+1,igsp) ) *
     .                                            (ty0 - ty1)/mg(igsp)
            endif       # Better interpolation of nuix could be done here
            nconv = 2.0*(ngy0(ix,iy,igsp)*ngy1(ix,iy,igsp)) /
     .                  (ngy0(ix,iy,igsp)+ngy1(ix,iy,igsp)) 
c...   Use upwind for "convective" grad T term if methgy .ne. 2
            if(methgy.ne.2) nconv =
     .                         ngy0(ix,iy,igsp)*0.5*(1+sign(1.,qtgf)) +
     .                         ngy1(ix,iy,igsp)*0.5*(1-sign(1.,qtgf))
            qsh = csh * (lng(ix,iy,igsp)-lng(ix,iy+1,igsp)) + qtgf
            qr = abs(qsh/qfl)
            if(iy.eq.0 .and. iymnbcl.eq.1) then
               qr = gcfacgy*qr
               qtgf = gcfacgy*qtgf
            endif
            if(iy.eq.ny .and. iymxbcl.eq.1) then
               qr = gcfacgy*qr
               qtgf = gcfacgy*qtgf
            endif
            conyg(ix,iy) = csh / (1 + qr**flgamg)**(1/flgamg)
            if (isdifyg_aug .eq. 1) conyg(ix,iy) = csh*(1+qr) #augment diffusion

c...  the temperature gradient term is included in floyg
	    floyg(ix,iy) = qtgf / (1 + qr**flgamg)**(1/flgamg)
c...  now add the convective velocity for the charge-exchange species
         if(igsp .eq. 1) floyg(ix,iy) =  
     .             floyg(ix,iy)+cngfloy(1)*sy(ix,iy)*vy(ix,iy,1)

         floyg(ix,iy)=floyg(ix,iy)*2/(lng(ix,iy,igsp)+lng(ix,iy+1,igsp))
        end do
      end do
      return
      END SUBROUTINE ng_cf_y_log


      SUBROUTINE ng_fx_nonog_log(ixs, ixe, iys, iye, igsp, lng, tg,
     .     nuix, nuiz, flngxy)
c     The non-orthogonal x log-flux flngxy of ineudif = 3, limited
c     by flalfgxy except at the plates (T444)
c REACH flngxy <- lng x 0:+1 y -1:+1 ; tg x 0:+1 y 0:0 ; nuix x 0:+1 y 0:0 ; nuiz x 0:+1 y 0:0
      implicit none
      use Dim, only: nx, ny, ngsp, nxpt
      use Coefeq, only: rld2dxg
      use Comgeo, only: dxnog, gxf, sx
      use Compla, only: mg
      use Comtra, only: flalfgxya, flalfgxy
      use Indices_domain_dcl, only: ixmnbcl, ixmxbcl
      use Noggeo, only: fym, fy0, fyp, fymx, fypx, cosangfx
      use Phyvar, only: ev, rt8opi
      use Selec, only: ixm1, ixp1
      use Share, only: cutlo
      use UEpar, only: temin, qfl
      use Xpoint_indices, only: ixlb, ixrb
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: lng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: tg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuix(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: flngxy(0:nx+1,0:ny+1,1:ngsp)
      integer iy, iy1, ix, ix1, ix2, ix3, ix4, ix5, ix6, jx
      real grdnv, difgx2, t0, t1, vtn, vtnp
      logical isxyfl
      real flxlimpl
      logical closed_face
      real ave
      ave(t0,t1) = 2*t0*t1 / (cutlo+t0+t1)
         do iy = iys, iye
            iy1 = max(iy-1,0)
            do ix = ixs, ixe
               ix1 = ixm1(ix,iy)
               ix2 = ixp1(ix,iy)
               ix3 = ixm1(ix,iy1)
               ix4 = ixp1(ix,iy1)
               ix5 = ixm1(ix,iy+1)
               ix6 = ixp1(ix,iy+1) 
ccc            MER: Set flag to apply xy flux limit except at target plates
               isxyfl = .true.
               do jx = 1, nxpt
                  if ( (ix==ixlb(jx).and.ixmnbcl==1) .or.
     .                 (ix==ixrb(jx).and.ixmxbcl==1.and..not.closed_face(ix,iy)) )isxyfl = .false.
               enddo
               grdnv =( (fym (ix,iy,1)*lng(ix2,iy1 ,igsp) + 
     .                   fy0 (ix,iy,1)*lng(ix2,iy  ,igsp) +
     .                   fyp (ix,iy,1)*lng(ix2,iy+1,igsp) + 
     .                   fymx(ix,iy,1)*lng(ix ,iy1 ,igsp) +
     .                   fypx(ix,iy,1)*lng(ix, iy+1,igsp))
     .                - (fym (ix,iy,0)*lng(ix ,iy1 ,igsp) +
     .                   fy0 (ix,iy,0)*lng(ix ,iy  ,igsp) +
     .                   fyp (ix,iy,0)*lng(ix ,iy+1,igsp) +
     .                   fymx(ix,iy,0)*lng(ix4,iy1 ,igsp) + 
     .                   fypx(ix,iy,0)*lng(ix6,iy+1,igsp)) ) / 
     .                                                  dxnog(ix,iy)

               difgx2 = ave( tg(ix ,iy,igsp)/nuix(ix ,iy,igsp),
     .                       tg(ix2,iy,igsp)/nuix(ix2,iy,igsp) )/mg(igsp)
     .                         + rld2dxg(igsp)**2*(1/gxf(ix,iy)**2)*
     .                           0.5*(nuiz(ix,iy,igsp)+nuiz(ix2,iy,igsp))

               flngxy(ix,iy,igsp) = difgx2*(grdnv/cosangfx(ix,iy) -
     .                             (lng(ix2,iy,igsp) - lng(ix,iy,igsp))*
     .                                 gxf(ix,iy) ) * sx(ix,iy)

c...  Now flux limit with flalfgxy
               t0 = max(tg(ix,iy,igsp),temin*ev)
               t1 = max(tg(ix2,iy,igsp),temin*ev)
               vtn = sqrt( t0/mg(igsp) )
               vtnp = sqrt( t1/mg(igsp) )
               qfl = flxlimpl(ix,iy,flalfgxya(ix,igsp),flalfgxy(igsp))*sx(ix,iy)* (vtn + vtnp)*rt8opi/8
ccc   MER NOTE:  no xy flux limit for ix=0 or ix=nx in original code
               if (isxyfl) then
c...  (T444: limits flngxy, the log flux used below; it limited fngxy,
c...  which this routine neither computes nor reads)
                  flngxy(ix,iy,igsp) = flngxy(ix,iy,igsp) /
     .                           sqrt( 1 + (flngxy(ix,iy,igsp)/qfl)**2 )
               endif
            end do
        end do
      return
      END SUBROUTINE ng_fx_nonog_log


      SUBROUTINE ng_fx_nonog_sub(ixs, ixe, iys, iye, igsp, flngxy,
     .     flngx)
c     flngx -= flngxy (ineudif = 3, non-orthogonal mesh)
c REACH flngx <- flngxy x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, ngsp
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: flngxy(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: flngx(0:nx+1,0:ny+1,1:ngsp)
      integer iy, ix
            do iy = iys, iye
              do ix = ixs, ixe
                flngx(ix,iy,igsp)= flngx(ix,iy,igsp)-flngxy(ix,iy,igsp)
              enddo
            enddo
      return
      END SUBROUTINE ng_fx_nonog_sub


      SUBROUTINE ng_cf_vel_log(ixs, ixe, iys, iye, igsp, flngx, flngy,
     .     uug, vyg, vy)
c     The gas velocities of ineudif = 3: uug = flngx/sx, vyg =
c     flngy/sy, the atoms' vy(,,iigsp); uug = 0 on a closed cut of
c     a half or slab domain (rows up to iysptrx1, as today)
c REACH uug <- flngx x 0:0 y 0:0
c REACH vyg <- flngy x 0:0 y 0:0
c REACH vy <- flngy x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      use Bcond, only: isfixlb, isfixrb
      use Comgeo, only: sx, sy
      use Selec, only: ixp1
      use UEpar, only: isupgon, iigsp
      use Xpoint_indices, only: iysptrx1, ixpt2, ixpt1
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: flngx(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: flngy(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: uug(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: vyg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: vy(0:nx+1,0:ny+1,1:nisp)
      integer iy, ix, ix1
      do iy = iys, iye
         do ix = ixs, ixe
            ix1 = ixp1(ix,iy)
            uug(ix,iy,igsp) = flngx(ix,iy,igsp) / sx(ix,iy)
            vyg(ix,iy,igsp) = flngy(ix,iy,igsp) / sy(ix,iy)
c --------------- transfer inertial gas velocities to neutral ion species
            if (isupgon(igsp).eq.1) then
               vy(ix,iy,iigsp) = vyg(ix,iy,igsp)
cc               uu(ix,iy,iigsp) = uug(ix,iy,igsp)
            end if
         enddo
cfw ----   If doing only the outer half we want this boundary condition:
         if (iy.le.iysptrx1(1) .and. ixpt2(1).ge.0 .and.
     .       (isfixlb(1).eq.2 .or. (ixpt1(1).lt.0 .and. iysptrx1(1).gt.0)))
     .      uug(ixpt2(1),iy,igsp) = 0
cfw ----   and its mirror on the right (tracker T301); a half slab with a core
cfw ----   closes its cut for every isfix value (tracker T230):
         if (iy.le.iysptrx1(1) .and. ixpt1(1).ge.0 .and.
     .       (isfixrb(1).eq.2 .or. (ixpt2(1).gt.nx .and. iysptrx1(1).gt.0)))
     .      uug(ixpt1(1),iy,igsp) = 0
      enddo
      return
      END SUBROUTINE ng_cf_vel_log


      SUBROUTINE ng_fx_from_log(ixs, ixe, iys, iye, igsp, lng, flngx,
     .     fngx)
c     fngx = flngx times the face density exp((lng+lng(ixp1))/2)
c     (ineudif = 3)
c REACH fngx <- flngx x 0:0 y 0:0 ; lng x 0:+1 y 0:0
      implicit none
      use Dim, only: nx, ny, ngsp
      use Selec, only: ixp1
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: lng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: flngx(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: fngx(0:nx+1,0:ny+1,1:ngsp)
      integer iy, ix, ix2
      do iy = iys, iye
         do ix = ixs, ixe
            ix2 = ixp1(ix,iy)
            fngx(ix,iy,igsp) = flngx(ix,iy,igsp) *
     .                     exp(0.5*(lng(ix,iy,igsp)+lng(ix2,iy,igsp)))
         enddo
      enddo
      return
      END SUBROUTINE ng_fx_from_log


      SUBROUTINE ng_fy_from_log(ixs, ixe, iys, iye, igsp, lng, flngy,
     .     fngy)
c     fngy = flngy times exp((lng+lng(iy+1))/2) (ineudif = 3)
c REACH fngy <- flngy x 0:0 y 0:0 ; lng x 0:0 y 0:+1
      implicit none
      use Dim, only: nx, ny, ngsp
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: lng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: flngy(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: fngy(0:nx+1,0:ny+1,1:ngsp)
      integer iy, ix
      do iy = iys, iye
         do ix = ixs, ixe
            fngy(ix,iy,igsp) = flngy(ix,iy,igsp) *
     .                     exp(0.5*(lng(ix,iy,igsp)+lng(ix,iy+1,igsp)))
         enddo
      enddo
      return
      END SUBROUTINE ng_fy_from_log


      SUBROUTINE ng_cf_x_old(ixs, ixe, iys, iye, igsp, methgx, ng, tg,
     .     logtg, nuix, nuiz, uu, vygtan, conxg, floxg)
c     The x-face gas coefficients of the old model (neudifo,
c     ineudif not 1-3): conxg, floxg, vygtan (isintlog: linear or
c     log corner temperatures); conxg(nx+1,iy) = 0 on each row
c REACH conxg <- ng x 0:+1 y 0:0 ; tg x 0:+1 y 0:0 ; nuix x 0:+1 y 0:0 ; nuiz x 0:+1 y 0:0
c REACH conxg <- tg x 0:+1 y -1:+1 ; logtg x 0:+1 y -1:+1 if isnonog == 1
c REACH floxg <- ng x 0:+1 y 0:0 ; tg x 0:+1 y 0:0 ; nuix x 0:+1 y 0:0 ; nuiz x 0:+1 y 0:0 ; uu x 0:0 y 0:0
c REACH floxg <- tg x 0:+1 y -1:+1 ; logtg x 0:+1 y -1:+1 if isnonog == 1
c REACH vygtan <- tg x 0:+1 y -1:+1 ; logtg x 0:+1 y -1:+1 ; nuix x 0:+1 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp, nxpt
      use Coefeq, only: cdifg, rld2dxg, cngfx, cngflox
      use Comgeo, only: sx, gx, gxf, dxnog
      use Compla, only: mg
      use Comtra, only: flalfgxa, flalfgx, isgasdc, difcng, gcfacgx
      use Comtra, only: flgamg, isdifxg_aug
      use Indices_domain_dcl, only: ixmxbcl, ixmnbcl
      use Locflux, only: fgtdx
      use Noggeo, only: fym, fy0, fyp, fymx, fypx, cosangfx
      use Phyvar, only: ev, rt8opi
      use Selec, only: ixp1, stretcx
      use Share, only: isnonog, islimon, ix_lim, iy_lims, cutlo
      use UEpar, only: temin, qfl, csh, isintlog, isupgon, qsh
      use Xpoint_indices, only: ixrb, ixlb
      integer, intent(in) :: ixs, ixe, iys, iye, igsp, methgx
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: tg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: logtg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuix(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: uu(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: vygtan(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: conxg(0:nx+1,0:ny+1)
      real, intent(inout) :: floxg(0:nx+1,0:ny+1)
      integer iy, ix, iy1, iy2, ix2, ix4, ix6, jx
      real t0, t1, vtn, vtnp, qtgf, grdnv, nconv, qr
      real flxlimpl
      logical closed_face
      real ave
      ave(t0,t1) = 2*t0*t1 / (cutlo+t0+t1)
      do iy = iys, iye
         do ix = ixs, ixe
            iy1 = max(0,iy-1)
            iy2 = min(ny+1,iy+1)
            ix2 = ixp1(ix,iy)
            ix4 = ixp1(ix,iy1)
            ix6 = ixp1(ix,iy2)
            t0 = max(tg(ix,iy,igsp),temin*ev)
            t1 = max(tg(ix2,iy,igsp),temin*ev)
            vtn = sqrt( t0/mg(igsp) )
            vtnp = sqrt( t1/mg(igsp) )
            qfl = flxlimpl(ix,iy,flalfgxa(ix,igsp),flalfgx(igsp)) * sx(ix,iy) * (vtn + vtnp)*rt8opi*
     .           (ng(ix,iy,igsp)*gx(ix,iy) + ng(ix2,iy,igsp)*gx(ix2,iy))
     .                                      / (8*(gx(ix,iy)+gx(ix2,iy)))
c            csh = sx(ix,iy) * gxf(ix,iy) *
c     .                 (stretcx(ix,iy)*vtn**2+stretcx(ix2,iy)*vtnp**2)/
c     .                 (nuix(ix,iy,igsp)+nuix(ix2,iy,igsp))
            csh = (1-isgasdc) * cdifg(igsp)* sx(ix,iy) * gxf(ix,iy) *
     .                ave( stretcx(ix,iy)*vtn**2/nuix(ix,iy,igsp),
     .                     stretcx(ix2,iy)*vtnp**2/nuix(ix2,iy,igsp) ) +
     .              isgasdc * sx(ix,iy) * gxf(ix,iy) * difcng +
     .                       rld2dxg(igsp)**2*sx(ix,iy)*(1/gxf(ix,iy))*
     .                          0.5*(nuiz(ix,iy,igsp)+nuiz(ix2,iy,igsp))
            qtgf = cngfx(igsp) * flxlimpl(ix,iy,fgtdx(ix),1.) * sx(ix,iy) *
     .            ave( stretcx(ix,iy)*gx(ix,iy)/nuix(ix,iy,igsp) ,
     .                 stretcx(ix2,iy)*gx(ix2,iy)/nuix(ix2,iy,igsp) )
     .                     * (vtn**2 - vtnp**2)
            vygtan(ix,iy,igsp) = 0.
            if (isnonog .eq. 1 .and. iy .le. ny) then
               if (isintlog .eq. 0) then
                  grdnv =( fym (ix,iy,1)*tg(ix2,iy1,igsp) +
     .                     fy0 (ix,iy,1)*tg(ix2,iy ,igsp) +
     .                     fyp (ix,iy,1)*tg(ix2,iy2,igsp) +
     .                     fymx(ix,iy,1)*tg(ix ,iy1,igsp) +
     .                     fypx(ix,iy,1)*tg(ix, iy2,igsp) -
     .                     fym (ix,iy,0)*tg(ix ,iy1,igsp) -
     .                     fy0 (ix,iy,0)*tg(ix ,iy ,igsp) -
     .                     fyp (ix,iy,0)*tg(ix ,iy2,igsp) - 
     .                     fymx(ix,iy,0)*tg(ix4,iy1,igsp) -
     .                     fypx(ix,iy,0)*tg(ix6,iy2,igsp) )/dxnog(ix,iy)
               elseif (isintlog .eq. 1) then
                  grdnv =( exp( fym (ix,iy,1)*logtg(ix2,iy1,igsp) +
     .                          fy0 (ix,iy,1)*logtg(ix2,iy ,igsp) +
     .                          fyp (ix,iy,1)*logtg(ix2,iy2,igsp) +
     .                          fymx(ix,iy,1)*logtg(ix ,iy1,igsp) +
     .                          fypx(ix,iy,1)*logtg(ix, iy2,igsp) )
     .                    -exp( fym (ix,iy,0)*logtg(ix ,iy1,igsp) +
     .                          fy0 (ix,iy,0)*logtg(ix ,iy ,igsp) +
     .                          fyp (ix,iy,0)*logtg(ix ,iy2,igsp) + 
     .                          fymx(ix,iy,0)*logtg(ix4,iy1,igsp) +
     .                          fypx(ix,iy,0)*logtg(ix6,iy2,igsp) ) )/ 
     .                                                      dxnog(ix,iy)
               endif
               vygtan(ix,iy,igsp) = ( cngfx(igsp) / (mg(igsp)*0.5*
     .                         (nuix(ix,iy,igsp)+nuix(ix2,iy,igsp))) ) *
     .                             ( grdnv/cosangfx(ix,iy) - 
     .                             (tg(ix2,iy,igsp) - tg(ix,iy,igsp))
     .                                                 * gxf(ix,iy) ) 
               if (islimon.eq.1.and. ix.eq.ix_lim.and. iy.ge.iy_lims) then
                  vygtan(ix,iy,igsp) = 0.
               endif
               if (nxpt==2 .and. ix==ixrb(1)+1 .and. ixmxbcl==1) then
                  vygtan(ix,iy,igsp) = 0.
               endif
            endif
c --- In the neutral momentum case we are after the 2-direction flux,
c --- which has no non-orthogonal part.
            qtgf = qtgf - (1-isupgon(igsp))*vygtan(ix,iy,igsp)*sx(ix,iy)
            nconv = 2.0*(ng(ix,iy,igsp)*ng(ix2,iy,igsp)) /
     .                  (ng(ix,iy,igsp)+ng(ix2,iy,igsp))
c...   Use upwind for "convective" grad T term if methgx .ne. 2
            if(methgx.ne.2) nconv =
     .                         ng(ix ,iy,igsp)*0.5*(1+sign(1.,qtgf)) +
     .                         ng(ix2,iy,igsp)*0.5*(1-sign(1.,qtgf))
            qsh = csh * (ng(ix,iy,igsp)-ng(ix2,iy,igsp)) + qtgf * nconv
            qr = abs(qsh/qfl)
c...  Because guard-cell values may be distorted from B.C., possibly omit terms on
c...  boundary face - shouldnt matter(just set BC) except for guard-cell values
            do jx = 1, nxpt
               if( (ix==ixlb(jx).and.ixmnbcl==1) .or.
     .             (ix==ixrb(jx).and.ixmxbcl==1.and..not.closed_face(ix,iy)) ) then
                  qr = gcfacgx*qr
                  qtgf = gcfacgx*qtgf
               endif
            enddo
            conxg(ix,iy) = csh / (1 + qr**flgamg)**(1/flgamg)
            if (isdifxg_aug .eq. 1) conxg(ix,iy) = csh*(1+qr) #augment diffusion

c...  the temperature gradient term is included in floxg
            floxg(ix,iy) = qtgf / (1 + qr**flgamg)**(1/flgamg)
c...  now add the convective velocity for charge-exchange neutrals
         if(igsp .eq. 1) floxg(ix,iy) = 
     .             floxg(ix,iy) + cngflox(1)*sx(ix,iy)*uu(ix,iy,1)

         end do
         conxg(nx+1,iy) = 0
       end do
      return
      END SUBROUTINE ng_cf_x_old


      SUBROUTINE ng_cf_y_old(ixs, ixe, iys, iye, igsp, methgy, tg,
     .     logtg, ngy0, ngy1, nuix, nuiz, vy, conyg, floyg)
c     The y-face gas coefficients of the old model (neudifo): conyg,
c     floyg, flux limited
c REACH conyg <- tg x 0:0 y 0:+1 ; ngy0 x 0:0 y 0:0 ; ngy1 x 0:0 y 0:0 ; nuix x 0:0 y 0:+1 ; nuiz x 0:0 y 0:+1
c REACH conyg <- tg x -1:+1 y 0:+1 ; logtg x -1:+1 y 0:+1 if isnonog == 1
c REACH floyg <- tg x 0:0 y 0:+1 ; ngy0 x 0:0 y 0:0 ; ngy1 x 0:0 y 0:0 ; nuix x 0:0 y 0:+1 ; nuiz x 0:0 y 0:+1 ; vy x 0:0 y 0:0
c REACH floyg <- tg x -1:+1 y 0:+1 ; logtg x -1:+1 y 0:+1 if isnonog == 1
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      use Coefeq, only: cdifg, rld2dyg, cngfy, cngfloy
      use Comgeo, only: sy, gy, dynog
      use Compla, only: mg
      use Comtra, only: flalfgya, isgasdc, difcng, gcfacgy, flgamg
      use Comtra, only: isdifyg_aug
      use Indices_domain_dcl, only: iymnbcl, iymxbcl
      use Locflux, only: fgtdy
      use Noggeo, only: fxm, fx0, fxp, fxmy, fxpy
      use Phyvar, only: ev, rt8opi
      use Selec, only: ixm1, ixp1
      use Share, only: isnonog, cutlo
      use UEpar, only: temin, qfl, csh, isintlog, qsh
      integer, intent(in) :: ixs, ixe, iys, iye, igsp, methgy
      real, intent(in) :: tg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: logtg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: ngy0(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: ngy1(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuix(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: vy(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: conyg(0:nx+1,0:ny+1)
      real, intent(inout) :: floyg(0:nx+1,0:ny+1)
      integer iy, ix
      real t0, t1, vtn, vtnp, qtgf, ty0, ty1, nconv, qr
      real ave
      ave(t0,t1) = 2*t0*t1 / (cutlo+t0+t1)
      do iy = iys, iye
         do ix = ixs, ixe
	    t0 = max(tg(ix,iy,igsp),temin*ev)
	    t1 = max(tg(ix,iy+1,igsp),temin*ev)
            vtn = sqrt( t0/mg(igsp) )
            vtnp = sqrt( t1/mg(igsp) )
            qfl = flalfgya(iy,igsp) * sy(ix,iy) * (vtn + vtnp)*rt8opi*
     .                              ( ngy0(ix,iy,igsp)*gy(ix,iy) + 
     .                                ngy1(ix,iy,igsp)*gy(ix,iy+1) ) / 
     .                                     (8*(gy(ix,iy)+gy(ix,iy+1)))
            csh = (1-isgasdc) * (cdifg(igsp) *sy(ix,iy) /dynog(ix,iy)) *
     .                            ave( vtn**2/nuix(ix,iy,igsp) ,
     .                                 vtnp**2/nuix(ix,iy+1,igsp) ) +
     .            isgasdc * sy(ix,iy) * difcng / dynog(ix,iy) +
     .                      rld2dyg(igsp)**2*sy(ix,iy)*dynog(ix,iy)*
     .                       0.5*(nuiz(ix,iy,igsp)+nuiz(ix,iy+1,igsp))
c               csh = sy(ix,iy) * ( ((vtn**2+vtnp**2)/ dynog(ix,iy)) /
c     .                 (nuix(ix,iy,igsp)+nuix(ix,iy+1,igsp)) )
            qtgf = cngfy(igsp) * fgtdy(iy) * sy(ix,iy) * 
     .                     ave( gy(ix,iy)/nuix(ix,iy,igsp) ,
     .                          gy(ix,iy+1)/nuix(ix,iy+1,igsp) )
     .                    * (vtn**2 - vtnp**2)
            if (isnonog.eq.1 .and. iy.le.ny) then
              if (isintlog .eq. 0) then
                ty0 = fxm (ix,iy,0)*tg(ixm1(ix,iy)  ,iy  ,igsp) + 
     .                fx0 (ix,iy,0)*tg(ix           ,iy  ,igsp) +
     .                fxp (ix,iy,0)*tg(ixp1(ix,iy)  ,iy  ,igsp) +
     .                fxmy(ix,iy,0)*tg(ixm1(ix,iy+1),iy+1,igsp) +
     .                fxpy(ix,iy,0)*tg(ixp1(ix,iy+1),iy+1,igsp)
                ty1 = fxm (ix,iy,1)*tg(ixm1(ix,iy+1),iy+1,igsp) + 
     .                fx0 (ix,iy,1)*tg(ix           ,iy+1,igsp) +
     .                fxp (ix,iy,1)*tg(ixp1(ix,iy+1),iy+1,igsp) +
     .                fxmy(ix,iy,1)*tg(ixm1(ix,iy)  ,iy  ,igsp) +
     .                fxpy(ix,iy,1)*tg(ixp1(ix,iy)  ,iy  ,igsp)
              elseif (isintlog .eq. 1) then
                ty0=exp(fxm (ix,iy,0)*logtg(ixm1(ix,iy)  ,iy  ,igsp) + 
     .                  fx0 (ix,iy,0)*logtg(ix           ,iy  ,igsp) +
     .                  fxp (ix,iy,0)*logtg(ixp1(ix,iy)  ,iy  ,igsp) +
     .                  fxmy(ix,iy,0)*logtg(ixm1(ix,iy+1),iy+1,igsp) +
     .                  fxpy(ix,iy,0)*logtg(ixp1(ix,iy+1),iy+1,igsp) )
                ty1=exp(fxm (ix,iy,1)*logtg(ixm1(ix,iy+1),iy+1,igsp) + 
     .                  fx0 (ix,iy,1)*logtg(ix           ,iy+1,igsp) +
     .                  fxp (ix,iy,1)*logtg(ixp1(ix,iy+1),iy+1,igsp) +
     .                  fxmy(ix,iy,1)*logtg(ixm1(ix,iy)  ,iy  ,igsp) +
     .                  fxpy(ix,iy,1)*logtg(ixp1(ix,iy)  ,iy  ,igsp) )
              endif
              qtgf = cngfy(igsp) * fgtdy(iy) * sy(ix,iy) * 
     .                      ave( gy(ix,iy)/nuix(ix,iy,igsp) ,
     .                           gy(ix,iy+1)/nuix(ix,iy+1,igsp) ) *
     .                                            (ty0 - ty1)/mg(igsp)
            endif       # Better interpolation of nuix could be done here
            nconv = 2.0*(ngy0(ix,iy,igsp)*ngy1(ix,iy,igsp)) /
     .                  (ngy0(ix,iy,igsp)+ngy1(ix,iy,igsp)) 
c...   Use upwind for "convective" grad T term if methgy .ne. 2
            if(methgy.ne.2) nconv =
     .                         ngy0(ix,iy,igsp)*0.5*(1+sign(1.,qtgf)) +
     .                         ngy1(ix,iy,igsp)*0.5*(1-sign(1.,qtgf))
            qsh = csh * (ngy0(ix,iy,igsp)-ngy1(ix,iy,igsp)) + qtgf*nconv
            qr = abs(qsh/qfl)
            if(iy.eq.0 .and. iymnbcl.eq.1) then
               qr = gcfacgy*qr
               qtgf = gcfacgy*qtgf
            endif
            if(iy.eq.ny .and. iymxbcl.eq.1) then
               qr = gcfacgy*qr
               qtgf = gcfacgy*qtgf
            endif
            conyg(ix,iy) = csh / (1 + qr**flgamg)**(1/flgamg)
            if (isdifyg_aug .eq. 1) conyg(ix,iy) = csh*(1+qr) #augment diffusion

c...  the temperature gradient term is included in floyg
	    floyg(ix,iy) = qtgf / (1 + qr**flgamg)**(1/flgamg)  
c...  now add the convective velocity for the charge-exchange species
         if(igsp .eq. 1) floyg(ix,iy) = 
     .               floyg(ix,iy)+cngfloy(1)*sy(ix,iy)*vy(ix,iy,1)
         end do
        end do
      return
      END SUBROUTINE ng_cf_y_old


      SUBROUTINE ng_cf_vel_old(ixs, ixe, iys, iye, igsp, ng, fngx,
     .     fngy, uug, vyg, vy)
c     The gas velocities of the old model: uug, vyg, the atoms'
c     vy(,,iigsp); uug = 0 on a closed cut of a half or slab domain
c REACH uug <- fngx x 0:0 y 0:0 ; ng x 0:+1 y 0:0
c REACH vyg <- fngy x 0:0 y 0:0 ; ng x 0:0 y 0:+1
c REACH vy <- fngy x 0:0 y 0:0 ; ng x 0:0 y 0:+1
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      use Bcond, only: isfixlb, isfixrb
      use Comgeo, only: sx, sy
      use Selec, only: ixp1
      use UEpar, only: isupgon, iigsp
      use Xpoint_indices, only: iysptrx1, ixpt2, ixpt1
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: fngx(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: fngy(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: uug(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: vyg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: vy(0:nx+1,0:ny+1,1:nisp)
      integer iy, ix, ix1
      do iy = iys, iye
         do ix = ixs, ixe
            ix1 = ixp1(ix,iy)
            uug(ix,iy,igsp) = fngx(ix,iy,igsp) / (
     .                        0.5*(ng(ix,iy,igsp)+ng(ix1,iy,igsp))
     .                                                      *sx(ix,iy) )
            vyg(ix,iy,igsp) = fngy(ix,iy,igsp) / (
     .                        0.5*(ng(ix,iy,igsp)+ng(ix,iy+1,igsp))
     .                                                      *sy(ix,iy) )
            if (isupgon(igsp).eq.1) then
c --------------- We need to transfer the diffusive radial neutral
c --------------- velocity to the "ion" species containing the neutrals
               vy(ix,iy,iigsp) = vyg(ix,iy,igsp)
            end if
          end do
cfw ----   If doing only the outer half we want this boundary condition:
         if (iy.le.iysptrx1(1) .and. ixpt2(1).ge.0 .and.
     .       (isfixlb(1).eq.2 .or. (ixpt1(1).lt.0 .and. iysptrx1(1).gt.0)))
     .      uug(ixpt2(1),iy,igsp) = 0
cfw ----   and its mirror on the right (tracker T301); a half slab with a core
cfw ----   closes its cut for every isfix value (tracker T230):
         if (iy.le.iysptrx1(1) .and. ixpt1(1).ge.0 .and.
     .       (isfixrb(1).eq.2 .or. (ixpt2(1).gt.nx .and. iysptrx1(1).gt.0)))
     .      uug(ixpt1(1),iy,igsp) = 0
        end do
      return
      END SUBROUTINE ng_cf_vel_old


      SUBROUTINE ng_fy_lim_old(ixs, ixe, iys, iye, igsp, ng, fngy)
c     The old model's nlimgy pump-out factor on the y faces where
c     the flux runs against the density difference
c REACH fngy <- ng x 0:0 y 0:+1
      implicit none
      use Dim, only: nx, ny, ngsp
      use UEpar, only: nlimgy
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: fngy(0:nx+1,0:ny+1,1:ngsp)
      integer iy, ix
         do iy = iys, iye
            do ix = ixs, ixe
               if (nlimgy*fngy(ix,iy,igsp)*
     .                 (ng(ix,iy,igsp)-ng(ix,iy+1,igsp)) .lt. 0) then
                  fngy(ix,iy,igsp) = fngy(ix,iy,igsp)/( 1 - 2*nlimgy +
     .                      nlimgy*(ng(ix,iy+1,igsp)/ng(ix,iy,igsp)+
     .                              ng(ix,iy,igsp)/ng(ix,iy+1,igsp)) )
               endif
            enddo
         enddo     
      return
      END SUBROUTINE ng_fy_lim_old


      SUBROUTINE ng_fx_nonog_old(ixs, ixe, iys, iye, igsp, methgx, ng,
     .     logng, tg, nuix, nuiz, fngxy)
c     The old model's non-orthogonal x flux fngxy (methgx 6: log, 7:
c     inverse, else linear corner interpolation), not limited
c REACH fngxy <- ng x 0:+1 y -1:+1 ; logng x 0:+1 y -1:+1 ; tg x 0:+1 y 0:0 ; nuix x 0:+1 y 0:0 ; nuiz x 0:+1 y 0:0
      implicit none
      use Dim, only: nx, ny, ngsp
      use Coefeq, only: rld2dxg
      use Comgeo, only: dxnog, gxf, sx
      use Compla, only: mg
      use Noggeo, only: fym, fy0, fyp, fymx, fypx, cosangfx
      use Selec, only: ixm1, ixp1
      use Share, only: cutlo
      integer, intent(in) :: ixs, ixe, iys, iye, igsp, methgx
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: logng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: tg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuix(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: fngxy(0:nx+1,0:ny+1,1:ngsp)
      integer iy, iy1, ix, ix1, ix2, ix3, ix4, ix5, ix6
      real grdnv, difgx2, t0, t1
      real ave
      ave(t0,t1) = 2*t0*t1 / (cutlo+t0+t1)
         do iy = iys, iye
            iy1 = max(iy-1,0)
            do ix = ixs, ixe
               ix1 = ixm1(ix,iy)
               ix2 = ixp1(ix,iy)
               ix3 = ixm1(ix,iy1)
               ix4 = ixp1(ix,iy1)
               ix5 = ixm1(ix,iy+1)
               ix6 = ixp1(ix,iy+1) 
               if (methgx .eq. 6) then  # log interpolation
               grdnv =( exp(fym (ix,iy,1)*logng(ix2,iy1 ,igsp) + 
     .                      fy0 (ix,iy,1)*logng(ix2,iy  ,igsp) +
     .                      fyp (ix,iy,1)*logng(ix2,iy+1,igsp) + 
     .                      fymx(ix,iy,1)*logng(ix ,iy1 ,igsp) +
     .                      fypx(ix,iy,1)*logng(ix, iy+1,igsp))
     .                - exp(fym (ix,iy,0)*logng(ix ,iy1 ,igsp) +
     .                      fy0 (ix,iy,0)*logng(ix ,iy  ,igsp) +
     .                      fyp (ix,iy,0)*logng(ix ,iy+1,igsp) +
     .                      fymx(ix,iy,0)*logng(ix4,iy1 ,igsp) + 
     .                      fypx(ix,iy,0)*logng(ix6,iy+1,igsp)) ) / 
     .                                                  dxnog(ix,iy)
               elseif (methgx .eq. 7) then  # inverse interpolation
               grdnv =( 1/(fym (ix,iy,1)/ng(ix2,iy1 ,igsp) + 
     .                     fy0 (ix,iy,1)/ng(ix2,iy  ,igsp) +
     .                     fyp (ix,iy,1)/ng(ix2,iy+1,igsp) + 
     .                     fymx(ix,iy,1)/ng(ix ,iy1 ,igsp) +
     .                     fypx(ix,iy,1)/ng(ix, iy+1,igsp))
     .                - 1/(fym (ix,iy,0)/ng(ix ,iy1 ,igsp) +
     .                     fy0 (ix,iy,0)/ng(ix ,iy  ,igsp) +
     .                     fyp (ix,iy,0)/ng(ix ,iy+1,igsp) +
     .                     fymx(ix,iy,0)/ng(ix4,iy1 ,igsp) + 
     .                     fypx(ix,iy,0)/ng(ix6,iy+1,igsp)) ) / 
     .                                                  dxnog(ix,iy)
               else                   # linear interpolation
               grdnv =( (fym (ix,iy,1)*ng(ix2,iy1 ,igsp) + 
     .                   fy0 (ix,iy,1)*ng(ix2,iy  ,igsp) +
     .                   fyp (ix,iy,1)*ng(ix2,iy+1,igsp) + 
     .                   fymx(ix,iy,1)*ng(ix ,iy1 ,igsp) +
     .                   fypx(ix,iy,1)*ng(ix, iy+1,igsp))
     .                - (fym (ix,iy,0)*ng(ix ,iy1 ,igsp) +
     .                   fy0 (ix,iy,0)*ng(ix ,iy  ,igsp) +
     .                   fyp (ix,iy,0)*ng(ix ,iy+1,igsp) +
     .                   fymx(ix,iy,0)*ng(ix4,iy1 ,igsp) + 
     .                   fypx(ix,iy,0)*ng(ix6,iy+1,igsp)) ) / 
     .                                                  dxnog(ix,iy)
               endif
               difgx2 = ave( tg(ix ,iy,igsp)/nuix(ix ,iy,igsp),
     .                       tg(ix2,iy,igsp)/nuix(ix2,iy,igsp) )/mg(igsp)
     .                         + rld2dxg(igsp)**2*(1/gxf(ix,iy)**2)*
     .                           0.5*(nuiz(ix,iy,igsp)+nuiz(ix2,iy,igsp))
               fngxy(ix,iy,igsp) = difgx2*(grdnv/cosangfx(ix,iy) -
     .                             (ng(ix2,iy,igsp) - ng(ix,iy,igsp))*
     .                                 gxf(ix,iy) ) * sx(ix,iy)
            end do
        end do
      return
      END SUBROUTINE ng_fx_nonog_old


      SUBROUTINE ng_fx_lim_old(ixs, ixe, iys, iye, igsp, ng, fngxy,
     .     fngx)
c     The old model's total x flux: fngx -= fngxy, then the nlimgx
c     pump-out factor where the flux runs against the density
c     difference
c REACH fngx <- ng x 0:+1 y 0:0 ; fngxy x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, ngsp
      use Selec, only: ixp1
      use UEpar, only: nlimgx
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: fngxy(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: fngx(0:nx+1,0:ny+1,1:ngsp)
      integer iy, ix, ix2
            do iy = iys, iye
               do ix = ixs, ixe
                  ix2 = ixp1(ix,iy)
                  fngx(ix,iy,igsp) = fngx(ix,iy,igsp) - fngxy(ix,iy,igsp)
c ...          adjust fluxes to prevent pump out
                  if (nlimgx*fngx(ix,iy,igsp)
     .                   *(ng(ix,iy,igsp)-ng(ix2,iy,igsp)) .lt. 0.) then
                    fngx(ix,iy,igsp) = fngx(ix,iy,igsp)/( 1 - 2*nlimgx +
     .                          nlimgx*(ng(ix2,iy,igsp)/ng(ix,iy,igsp) +
     .                                  ng(ix,iy,igsp)/ng(ix2,iy,igsp)) )
                  endif
               enddo
            enddo
      return
      END SUBROUTINE ng_fx_lim_old


      SUBROUTINE ng_cf_uu_old(ixs, ixe, iys, iye, igsp, ng, up, uug,
     .     vygtan, fngxy, uu)
c     The old model's atom velocity uu(,,iigsp): the parallel up
c     projected, plus the 2-direction uug, minus the non-orthogonal
c     vygtan and fngxy parts (isupgon)
c REACH uu <- up x 0:0 y 0:0 ; uug x 0:0 y 0:0 ; vygtan x 0:0 y 0:0 ; fngxy x 0:0 y 0:0 ; ng x 0:+1 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      use Comgeo, only: rrv, sx
      use Selec, only: ixp1
      use Share, only: isnonog
      use UEpar, only: iigsp
      integer, intent(in) :: ixs, ixe, iys, iye, igsp
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: uug(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: vygtan(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: fngxy(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: uu(0:nx+1,0:ny+1,1:nisp)
      integer iy, ix, ix2
         do iy = iys, iye
            do ix = ixs, ixe
               ix2 = ixp1(ix,iy)
               uu(ix,iy,iigsp) = rrv(ix,iy)*up(ix,iy,iigsp) +
     .              (1.-rrv(ix,iy)*rrv(ix,iy))*uug(ix,iy,igsp)
               if (isnonog .eq. 1) uu(ix,iy,iigsp) =
     .              uu(ix,iy,iigsp) - vygtan(ix,iy,igsp) -
     .              fngxy(ix,iy,igsp) / (sx(ix,iy)*
     .                    0.5*(ng(ix,iy,igsp)+ng(ix2,iy,igsp)))
            end do
        end do
      return
      END SUBROUTINE ng_cf_uu_old
