c!include "bbb.h"
c!include "../com/com.h"
c!include "../mppl.h"
c!include "../sptodp.h"


      SUBROUTINE calc_plasma_momentum_coeffs
c     Stage 25 (T482 M4): per species with a momentum equation the
c     convective and viscous conductances of the x faces (flox, conx) and
c     of the y faces (floy, cony; up_cf_tra_x, up_cf_tra_y), then the
c     inertial atoms' cony = 0 on a wall face with a zero-gradient up BC
c     (bc_up_cony_wall)
c STAGE 25 OUT flox,conx,floy,cony IN uu,up,v2,vytan,nm,visx,vy,vyup_use,visy
      IMPLICIT NONE
      Use(UEpar)
      Use(Compla)
      Use(Dim)
      Use(Selec)
      Use(Locflux)
      Use(Conduc)
      integer ifld

      do ifld = 1, nusp
      if(isupon(ifld) .ne. 0) then
         call up_cf_tra_x(i2omp, i6pomp, j4omp, j8omp, ifld, uu, up, v2,
     .        vytan, nm, visx, flox, conx)
         call up_cf_tra_y(i4omp, i8omp, j1omp1, j5omp, ifld, nm, vy,
     .        vyup_use, visy, floy, cony)
         if (isupgon(1) == 1 .and. zi(ifld) == 0.)
     .      call bc_up_cony_wall(i4omp, i8omp, j1omp1, j5omp, ifld, cony)
      end if
      end do

      END SUBROUTINE calc_plasma_momentum_coeffs


      SUBROUTINE up_cf_tra_x(ixs, ixe, iys, iye, ifld, uu, up, v2, vytan,
     .     nm, visx, flox, conx)
c     The x-face conductances of the up equation of species ifld at the
c     velocity-cell faces (the density-cell centres): the convective flox
c     from the mean of uu (for ifld = 1 with isimpon >= 5 from up, v2,
c     vytan: up(,,1) is the total mass velocity) and the viscous conx
c     (isgxvon = 0: dx = 1/gx, 1: the mean of the two gxf distances);
c     flox and conx are zero at ix = 0 of each row
c REACH flox <- uu x -1:0 y 0:0 ; up x -1:0 y 0:0 ; v2 x -1:0 y 0:0 ; vytan x -1:0 y 0:0 ; nm x 0:0 y 0:0
c REACH conx <- visx x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, nusp
      use Selec, only: ixm1
      use Comgeo, only: vol, gx, gxf, rrv
      use Bfield, only: rbfbt
      use Coefeq, only: cmfx
      use UEpar, only: isgxvon
      use Imprad, only: isimpon
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(in) :: uu(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: v2(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: vytan(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: nm(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: visx(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: flox(0:nx+1,0:ny+1,1:nusp)
      real, intent(inout) :: conx(0:nx+1,0:ny+1,1:nusp)
      integer iy, ix, ix1
      real uuv
         do iy = iys, iye
            flox(0,iy,ifld) = 0.0e0
            conx(0,iy,ifld) = 0.0e0
            do ix = ixs, ixe
               ix1 = ixm1(ix,iy)
               if (isimpon.ge.5 .and. ifld.eq.1) then
                   #up(,,1) is total mass vel, whereas uu(,,i) for each ion
                  uuv =0.5*( (up(ix1,iy,ifld)*rrv(ix1,iy)+
     .                        up(ix,iy,ifld)*rrv(ix,iy)) +
     .                     (v2(ix1,iy,ifld)+v2(ix,iy,ifld))*rbfbt(ix,iy)-
     .                     (vytan(ix1,iy,ifld)+vytan(ix,iy,ifld)) )
               else
                  uuv = 0.5 * (uu(ix1,iy,ifld)+uu(ix,iy,ifld))
               endif
               flox(ix,iy,ifld) = cmfx * nm(ix,iy,ifld) * uuv *
     .                          vol(ix,iy) * gx(ix,iy)
ccc Distance between veloc. cell centers:
               if (isgxvon .eq. 0) then     # dx(ix)=1/gx(ix)
                 conx(ix,iy,ifld) = visx(ix,iy,ifld) * vol(ix,iy) * gx(ix,iy)
     .                            * gx(ix,iy)
               elseif (isgxvon .eq. 1) then # dx(ix)=.5/gxf(ix-1) + .5/gxf(ix)
                 conx(ix,iy,ifld) = visx(ix,iy,ifld) * vol(ix,iy) * gx(ix,iy)
     .               * 2*gxf(ix,iy)*gxf(ix1,iy)/(gxf(ix,iy)+gxf(ix1,iy))
               endif
            end do
         end do
      return
      END SUBROUTINE up_cf_tra_x


      SUBROUTINE up_cf_tra_y(ixs, ixe, iys, iye, ifld, nm, vy, vyup_use,
     .     visy, floy, cony)
c     The y-face conductances of the up equation of species ifld, without
c     averaging over two ix cells: the convective floy (isugfm1side = 1
c     for atoms: vy of the left cell only; ifld = 1 adds the user
c     convection vyup_use) and the viscous cony (inertial atoms: the
c     corner visy once, T303; ishavisy = 1 harmonic means). The cell above
c     the face's right half is ix2's upper neighbour, the cell above
c     ix2 = ixp1(ix,iy) (T304): at a cut ixp1(ix,iy+1) is a cell that does
c     not touch ix2. Elsewhere the two are the same cell.
c REACH floy <- nm x 0:+1 y 0:+1 ; vy x 0:+1 y 0:0 ; vyup_use x 0:+1 y 0:0
c REACH cony <- visy x 0:+1 y 0:+1
      implicit none
      use Dim, only: nx, ny, nisp, nusp
      use Selec, only: ixp1
      use Comgeo, only: syv, gy
      use Compla, only: zi
      use Coefeq, only: cmfy
      use UEpar, only: isugfm1side, isupgon, ishavisy, cfaccony
      use Share, only: cutlo
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(in) :: nm(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: vy(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: vyup_use(0:nx+1,0:ny+1)
      real, intent(in) :: visy(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: floy(0:nx+1,0:ny+1,1:nusp)
      real, intent(inout) :: cony(0:nx+1,0:ny+1,1:nusp)
      integer iy, ix, ix2, ix4
      real t0, t1
      real ave
      ave(t0,t1) = 2*t0*t1 / (cutlo+t0+t1)
         do  iy = iys, iye
            do ix = ixs, ixe
               ix2 = ixp1(ix,iy)
               ix4 = ix2
               if(isugfm1side == 1 .and. zi(ifld) == 0.) then
                 floy(ix,iy,ifld) = (cmfy/4) * syv(ix,iy) *(
     .                    ave(nm(ix,iy,ifld),nm(ix,iy+1,ifld)) +
     .                    ave(nm(ix2,iy,ifld),nm(ix4,iy+1,ifld))) *
     .                       ( vy(ix,iy,ifld) + vy(ix,iy,ifld) )
               else
                 floy(ix,iy,ifld) = (cmfy/4) * syv(ix,iy) *(
     .                    ave(nm(ix,iy,ifld),nm(ix,iy+1,ifld)) +
     .                    ave(nm(ix2,iy,ifld),nm(ix4,iy+1,ifld))) *
     .                       ( vy(ix,iy,ifld) + vy(ix2,iy,ifld) )
                 if (ifld==1) then  # add user-specified convection
                    floy(ix,iy,ifld) = floy(ix,iy,ifld)+(cmfy/4)*syv(ix,iy) *(
     .                    ave(nm(ix,iy,ifld),nm(ix,iy+1,ifld)) +
     .                    ave(nm(ix2,iy,ifld),nm(ix4,iy+1,ifld))) *
     .                       ( vyup_use(ix,iy) + vyup_use(ix2,iy) )
                 endif
               endif
c ... The inertial atoms' visy(ix,iy) is already the value at the corner
c     (ix+1/2,iy+1/2) of the face (four-cell tg and ni, co_vis_atom):
c     cony reads it once, with each branch's own mean of gy (T303)
	     if (isupgon(1) == 1 .and. zi(ifld) == 0.) then
               if (ishavisy == 1) then
                 cony(ix,iy,ifld) = .5 * syv(ix,iy) * visy(ix,iy,ifld) *
     .                       (ave(gy(ix,iy), gy(ix,iy+1)) +
     .                        ave(gy(ix2,iy), gy(ix4,iy+1)))
               else
                 cony(ix,iy,ifld) = .25 * cfaccony*syv(ix,iy) *
     .                  visy(ix,iy,ifld) * ( gy(ix,iy) + gy(ix,iy+1) +
     .                                       gy(ix2,iy) + gy(ix4,iy+1) )
               endif
	     elseif(ishavisy == 1) then
               cony(ix,iy,ifld) = .5 * syv(ix,iy) *
     .                       (ave(visy(ix,iy,ifld)*gy(ix,iy),
     .                           visy(ix,iy+1,ifld)*gy(ix,iy+1)) +
     .                        ave(visy(ix2,iy,ifld)*gy(ix2,iy),
     .                            visy(ix4,iy+1,ifld) * gy(ix4,iy+1)))
             else
               cony(ix,iy,ifld) = .25 * cfaccony*syv(ix,iy) *
     .                       ( visy(ix,iy,ifld)*gy(ix,iy) +
     .                         visy(ix,iy+1,ifld)*gy(ix,iy+1) +
     .                         visy(ix2,iy,ifld)*gy(ix2,iy) +
     .                         visy(ix4,iy+1,ifld)*gy(ix4,iy+1) )
             endif

            end do
        end do
      return
      END SUBROUTINE up_cf_tra_y


      SUBROUTINE bc_up_cony_wall(ixs, ixe, iys, iye, ifld, cony)
c ... The inertial atoms' cony = 0 on a wall face whose up BC is zero
c     gradient (isupwiix/isupwoix = 2: no viscous flux through that face).
c     With isnonog = 1 fd2tra's face values mix in the poloidal
c     neighbours, so up(,0) = up(,1) alone does not zero it, and the
c     unlimited corner visy there (qsh = 0) made a wall momentum source
c     (the T303 fold of input_example). The inertial atoms only, on
c     purpose: the ions' cony on such faces has the same leak (follow-up
c     T303-1). Also where isuponxy = 0 (no BC row there; cony is then
c     unused). The faces iy = 0 (not core) and iy = ny of the range.
      implicit none
      use Dim, only: nx, ny, nusp
      use Comgeo, only: isixcore
      use Bcond, only: isupwiix, isupwoix
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(inout) :: cony(0:nx+1,0:ny+1,1:nusp)
      integer iy, ix
         do  iy = iys, iye
            do ix = ixs, ixe
               if ((iy == 0 .and. isixcore(ix) == 0 .and.
     .              isupwiix(ix,ifld) == 2) .or.
     .             (iy == ny .and. isupwoix(ix,ifld) == 2))
     .            cony(ix,iy,ifld) = 0.
            end do
         end do
      return
      END SUBROUTINE bc_up_cony_wall


      SUBROUTINE calc_plasma_momentum(xc, yc)
c     Stage 26 (T482 M5): per species with a momentum equation the
c     momentum fluxes fmix, fmiy (fd2tra) and the non-orthogonal fmixy
c     (up_fx_nonog), then the B-field drag into smoc (up_src_drag,
c     isupdrag = 1) and the X-point flux fix (up_xp_xpt, isnfmiy = 1)
c STAGE 26 OUT fmix,fmiy,fmixy,smoc,nixpt,visyxpt,upxpt,vyvxpt,vyhxpt,fmihxpt,fmivxpt IN flox,floy,conx,cony,up,visx,visy,tg,nm,ni,ti,vy
      IMPLICIT NONE
      Use(UEpar)
      Use(Compla)
      Use(Dim)
      Use(Selec)
      Use(Locflux)
      Use(Imprad)
      Use(Comgeo)
      Use(Bfield)
      Use(Coefeq)
      Use(Conduc)
      Use(Xpoint_indices)
      Use(Indices_domain_dcg)
      Use(Npes_mpi)
      Use(Comflo)
      Use(Share)
      Use(Noggeo)
      Use(Phyvar)
      Use(Comtra)
      Use(Rhsides)
      integer xc, yc
      integer ifld, k, k1, k2
      logical xptwin   # the window touches X-point k

*****************************************************************
*  Here starts the old MOMBAL_B2
*****************************************************************


*  ---------------------------------------------------------------------
*  loop over all species.
*  ---------------------------------------------------------------------

      do ifld = 1, nusp
      if(isupon(ifld) .ne. 0) then
*     ------------------------------------------------------------------
*     compute the residual.
*     ------------------------------------------------------------------
*  -- compute the momentum transport --

         call fd2tra (nx,ny,flox(:,:,ifld),floy(:,:,ifld),conx(:,:,ifld),cony(:,:,ifld),
     .                up(0:nx+1,0:ny+1,ifld),fmix(0:nx+1,0:ny+1,ifld),
     .                fmiy(0:nx+1,0:ny+1,ifld),1, methu)

      if (isnonog .eq. 1)
     .   call up_fx_nonog(i2omp, i5omp+1, j2omp, j5omp, ifld, up, visx,
     .        visy, tg, nm, fmixy)

c...  Viscous drag from the nonuniform B-field, added to smoc(,,1)
      if (isupdrag .eq. 1 .and. ifld .eq. 1)
     .   call up_src_drag(i2omp, i5omp, j2omp, j5omp, visx, up, ni, ti,
     .        smoc)

c...  Now fix the fluxes touching the x-point(s), where the evaluation
c...  window touches X-point k: today's tests of xc, yc, i1 and j1, made
c...  here and not in the term (T482 M5)
         do k = 1, nxpt   # loop over all x-points
           k1 = k      # region argument of ixpt1 that touches this x-point
           k2 = k-1    # region argument of ixpt2 that touches this x-point
           if (k==1) k2 = nxpt
           xptwin = .false.
	   if( ((2*(yc-iysptrx1(k1))-1)/4 .le. 1) .or. j1 == 0 ) then
           if( ((2*(xc-ixpt1(k1))-1)/4)*((2*(xc-ixpt2(k2))-1)/4).eq.0 .or. 
     .                                                        i1.eq.0 ) then
              xptwin = .true.
           endif
           endif
           if (xptwin .and. isnfmiy .eq. 1)
     .        call up_xp_xpt(k, ifld, ni, visy, up, vy, fmiy, nixpt,
     .             visyxpt, upxpt, vyvxpt, vyhxpt, fmihxpt, fmivxpt,
     .             smoc)
         enddo # end do-loop over nxpt x-points
        end if
        end do


      END SUBROUTINE calc_plasma_momentum


      SUBROUTINE up_src_drag(ixs, ixe, iys, iye, visx, up, ni, ti, smoc)
c     The parallel viscous drag of the main ions from a nonuniform B
c     (isupdrag = 1), added to smoc(,,1): the short mean-free-path drag
c     from the one-sided dB/ds, and the trapped-particle drag (sloppy),
c     mixed by the collisionality fraction frac_col. ACCUM smoc (stage
c     26, after up_src_gradp)
c REACH smoc <- visx x -1:+1 y 0:0 ; up x -1:+1 y 0:0 ; ni x 0:0 y 0:0 ; ti x 0:0 y 0:0 if isupdrag == 1
      implicit none
      use Dim, only: nx, ny, nisp, nusp
      use Selec, only: ixm1, ixp1
      use Comgeo, only: gxf, rrv, volv
      use Bfield, only: btot
      use Compla, only: mi
      use Phyvar, only: mp, ev
      use Comtra, only: frac_pt, con_leng
      integer, intent(in) :: ixs, ixe, iys, iye
      real, intent(in) :: visx(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ti(0:nx+1,0:ny+1)
      real, intent(inout) :: smoc(0:nx+1,0:ny+1,1:nusp)
      integer iy, ix, ix1, ix2
      real b_ctr, dbds_m, dbds_p, eta_h0, eta_hm, eta_hp, drag_1,
     .  drag_2, nu_ii, drag_3, mf_path, frac_col
        do iy = iys, iye
          do ix = ixs, ixe
            ix1 = ixm1(ix,iy)
            ix2 = ixp1(ix,iy)
c ...   First, the short mfp drag 
            b_ctr = 0.5*(btot(ix,iy)+btot(ix2,iy)) 
                    # derviatives dbds_m and dbds_p are one-sided
            dbds_m = (btot(ix,iy) - btot(ix1,iy))*
     .                                      gxf(ix1,iy)*rrv(ix1,iy)
            dbds_p = (btot(ix2,iy) - btot(ix,iy))*
     .                                        gxf(ix,iy)*rrv(ix,iy)
            eta_h0 = visx(ix,iy,1)/b_ctr**2.5
            eta_hm = 0.5*(visx(ix,iy,1)+visx(ix1,iy,1))/
     .                                              btot(ix,iy)**2.5
            eta_hp = 0.5*(visx(ix2,iy,1)+visx(ix,iy,1))/
     .                                              btot(ix2,iy)**2.5
            drag_1 = -2*eta_h0*0.5*(up(ix2,iy,1)-up(ix1,iy,1))*
     .                            (btot(ix2,iy)-btot(ix,iy))*
     .                                   (gxf(ix,iy)*rrv(ix,iy))**2
            drag_2 = up(ix,iy,1)*(eta_hp*dbds_p - eta_hm*dbds_m)*
     .                                        gxf(ix,iy)*rrv(ix,iy)
c ...   now for the trapped particle drag (sloppy)
            nu_ii = ni(ix,iy,1)*(2*mp/mi(1))**0.5/
     .                                   (3e12*(ti(ix,iy)*ev)**1.5)
            drag_3 = -mi(1)*ni(ix,iy,1)*up(ix,iy,1)*nu_ii*frac_pt
            mf_path = (2*ti(ix,iy)/mi(1))**0.5 / nu_ii
            frac_col = 1 / (1 + (mf_path/con_leng)**2)
            smoc(ix,iy,1) = smoc(ix,iy,1) + (0.6666667*frac_col*
     .                      b_ctr**2.5*(drag_1 + drag_2) +
     .                      (1 - frac_col)*drag_3) * volv(ix,iy)
          enddo
        enddo
      return
      END SUBROUTINE up_src_drag


      SUBROUTINE up_xp_xpt(k, ifld, ni, visy, up, vy, fmiy, nixpt,
     .     visyxpt, upxpt, vyvxpt, vyhxpt, fmihxpt, fmivxpt, smoc)
c     The momentum fluxes through the faces that touch X-point k
c     (isnfmiy = 1), for species ifld: fmiy is zeroed on the two radial
c     faces at the X-point, and the horizontal and vertical fluxes
c     fmihxpt, fmivxpt, built from the means of ni, visy, up and vy over
c     the X-point's cells, move momentum between the cells on the two
c     sides of the cut through smoc (a pair: what one side loses the
c     other gains). The cells are ixpt1(k), ixpt1(k)+1, ixpt2(k-1),
c     ixpt2(k-1)+1 at iysptrx1/2 and the row above: not a box in
c     neighbour hops, so the reach is the X-point's rows, x non-local.
c     The caller tests the evaluation window (xc, yc, i1, j1). ACCUM smoc
c     (stage 26, after up_src_drag)
c REACH smoc <- ni x row y -1:+1 ; visy x row y -1:+1 ; up x row y -1:+1 ; vy x row y -1:0 if isnfmiy == 1
c REACH nixpt <- ni x row y -1:+1 if isnfmiy == 1
c REACH visyxpt <- visy x row y -1:+1 if isnfmiy == 1
c REACH upxpt <- up x row y -1:+1 if isnfmiy == 1
c REACH vyvxpt <- vy x row y -1:0 if isnfmiy == 1
c REACH vyhxpt <- vy x row y -1:0 if isnfmiy == 1
c REACH fmihxpt <- ni x row y -1:+1 ; visy x row y -1:+1 ; up x row y -1:+1 ; vy x row y -1:0 if isnfmiy == 1
c REACH fmivxpt <- ni x row y -1:+1 ; visy x row y -1:+1 ; up x row y -1:+1 ; vy x row y -1:0 if isnfmiy == 1
      implicit none
      use Dim, only: nx, ny, nisp, nusp, nxpt
      use Xpoint_indices, only: ixpt1, ixpt2, iysptrx1, iysptrx2
      use Comgeo, only: ghxpt, gvxpt, sxyxpt
      use Comgeo, only: ghxpt_lower, gvxpt_lower, sxyxpt_lower
      use Comgeo, only: ghxpt_upper, gvxpt_upper, sxyxpt_upper
      use Compla, only: mi
      use Coefeq, only: cfnfmiy, cmfy
      integer, intent(in) :: k, ifld
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: visy(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: vy(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fmiy(0:nx+1,0:ny+1,1:nusp)
      real, intent(inout) :: nixpt(1:nusp,1:nxpt)
      real, intent(inout) :: visyxpt(1:nusp,1:nxpt)
      real, intent(inout) :: upxpt(1:nusp,1:nxpt)
      real, intent(inout) :: vyvxpt(1:nusp,1:nxpt)
      real, intent(inout) :: vyhxpt(1:nusp,1:nxpt)
      real, intent(inout) :: fmihxpt(1:nusp,1:nxpt)
      real, intent(inout) :: fmivxpt(1:nusp,1:nxpt)
      real, intent(inout) :: smoc(0:nx+1,0:ny+1,1:nusp)
      integer k1, k2
      real ghxk, gvxk, sxyk   # this X-point's ghxpt, gvxpt, sxyxpt (locals: no shared write, T65)
           k1 = k      # region argument of ixpt1 that touches this x-point
           k2 = k-1    # region argument of ixpt2 that touches this x-point
           if (k==1) k2 = nxpt

c ... This X-point's geometry into locals: assigning the shared ghxpt, gvxpt, sxyxpt
c ... here raced between OpenMP threads for nxpt = 2 (T65)
           ghxk = ghxpt
           gvxk = gvxpt
           sxyk = sxyxpt
           if (nxpt==2) then      # full double null
              if (k==1) then      # this is the lower x-point
                 ghxk = ghxpt_lower
                 gvxk = gvxpt_lower
                 sxyk = sxyxpt_lower
              elseif (k==2) then  # this is the upper x-point
                 ghxk = ghxpt_upper
                 gvxk = gvxpt_upper
                 sxyk = sxyxpt_upper
              endif
           endif

           fmiy(ixpt1(k1),iysptrx1(k1),ifld) = 0.
           fmiy(ixpt2(k2),iysptrx2(k2),ifld) = 0.
           nixpt(ifld,k1) = 0.125 * ( 
     .           ni(ixpt1(k1),iysptrx1(k1)  ,ifld) + ni(ixpt1(k1)+1,iysptrx1(k1)  ,ifld)
     .         + ni(ixpt1(k1),iysptrx1(k1)+1,ifld) + ni(ixpt1(k1)+1,iysptrx1(k1)+1,ifld)
     .         + ni(ixpt2(k2),iysptrx2(k2)  ,ifld) + ni(ixpt2(k2)+1,iysptrx2(k2)  ,ifld)
     .         + ni(ixpt2(k2),iysptrx2(k2)+1,ifld) + ni(ixpt2(k2)+1,iysptrx2(k2)+1,ifld) )
           visyxpt(ifld,k1) = 0.125 * ( 
     .        visy(ixpt1(k1),iysptrx1(k1)  ,ifld) + visy(ixpt1(k1)+1,iysptrx1(k1)  ,ifld)
     .      + visy(ixpt1(k1),iysptrx1(k1)+1,ifld) + visy(ixpt1(k1)+1,iysptrx1(k1)+1,ifld)
     .      + visy(ixpt2(k2),iysptrx2(k2)  ,ifld) + visy(ixpt2(k2)+1,iysptrx2(k2)  ,ifld)
     .      + visy(ixpt2(k2),iysptrx2(k2)+1,ifld) + visy(ixpt2(k2)+1,iysptrx2(k2)+1,ifld) )
           upxpt(ifld,k1) = 0.25 * (
     .           up(ixpt1(k1),iysptrx1(k1)  ,ifld) + up(ixpt2(k2),iysptrx2(k2)  ,ifld)
     .         + up(ixpt1(k1),iysptrx1(k1)+1,ifld) + up(ixpt2(k2),iysptrx2(k2)+1,ifld) )
           vyvxpt(ifld,k1) = (0.707*0.25) * (
     .           vy(ixpt1(k1)  ,iysptrx1(k1),ifld) - vy(ixpt2(k2)  ,iysptrx2(k2),ifld)
     .         - vy(ixpt1(k1)+1,iysptrx1(k1),ifld) + vy(ixpt2(k2)+1,iysptrx2(k2),ifld) )
           vyhxpt(ifld,k1) = (0.707*0.25) * (
     .         - vy(ixpt1(k1)  ,iysptrx1(k1),ifld) + vy(ixpt2(k2)  ,iysptrx2(k2),ifld)
     .         - vy(ixpt1(k1)+1,iysptrx1(k1),ifld) + vy(ixpt2(k2)+1,iysptrx2(k2),ifld) )
cccMER The convective contributions to fmihxpt and fmivxpt seem to have an
cccMER erroneous multiplicative factor -1/2 (from original code) ???
           fmihxpt(ifld,k1) = cfnfmiy*( - cmfy*(mi(ifld)/2)*sxyk*nixpt(ifld,k1)*
     .                     vyhxpt(ifld,k1)*upxpt(ifld,k1)
     .                   - sxyk*visyxpt(ifld,k1)*(up(ixpt2(k2),iysptrx2(k2)+1,ifld)
     .                     - up(ixpt1(k1),iysptrx1(k1)+1,ifld))*ghxk )
           fmivxpt(ifld,k1) = cfnfmiy*(- cmfy*(mi(ifld)/2)*sxyk*nixpt(ifld,k1)*
     .                     vyvxpt(ifld,k1)*upxpt(ifld,k1)
     .                   - sxyk*visyxpt(ifld,k1)*(up(ixpt2(k2),iysptrx2(k2),ifld)
     .                     - up(ixpt1(k1),iysptrx1(k1),ifld))*gvxk )
           smoc(ixpt1(k1),iysptrx1(k1)+1,ifld) = smoc(ixpt1(k1),iysptrx1(k1)+1,ifld) 
     .                                - fmihxpt(ifld,k1)
           smoc(ixpt2(k2),iysptrx2(k2)+1,ifld) = smoc(ixpt2(k2),iysptrx2(k2)+1,ifld) 
     .                                + fmihxpt(ifld,k1)
           smoc(ixpt1(k1),iysptrx1(k1)  ,ifld) = smoc(ixpt1(k1),iysptrx1(k1)  ,ifld) 
     .                                - fmivxpt(ifld,k1)
           smoc(ixpt2(k2),iysptrx2(k2)  ,ifld) = smoc(ixpt2(k2),iysptrx2(k2)  ,ifld) 
     .                                + fmivxpt(ifld,k1)
      return
      END SUBROUTINE up_xp_xpt


      SUBROUTINE up_src_gradp(ixs, ixe, iys, iye, ne, gpex, gpondpotx,
     .     pondomfpare_use, ni, gpix, pondomfpari_use, ex, frici, smoc)
c     The parallel forces of the up equations at the velocity cells, into
c     smoc (zeroed by calc_srcmod): with one ion momentum equation
c     (nusp-isupgon(1) = 1) the electron pressure gradient and
c     ponderomotive forces set smoc(,,1), and every ion species adds its
c     own pressure gradient (cpiup) and ponderomotive force to it; with
c     several, each species gets its pressure gradient, ponderomotive,
c     electric (qe*zi*ni*ex) and friction (frici) forces. Ions only (zi
c     > 1e-20), in species order. Called from calc_srcmod (T482 M5).
c     ACCUM smoc: the first write after calc_srcmod zeroes it, since its
c     electron part overwrites smoc(,,1) when nusp-isupgon(1) = 1
c REACH smoc <- ne x 0:+1 y 0:0 ; gpex x 0:0 y 0:0 ; gpondpotx x 0:0 y 0:0 ; pondomfpare_use x 0:0 y 0:0
c REACH smoc <- gpix x 0:0 y 0:0 ; pondomfpari_use x 0:0 y 0:0 ; ni x 0:+1 y 0:0 ; ex x 0:0 y 0:0 ; frici x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, nusp
      use Selec, only: ixp1
      use Comgeo, only: rrv, sx, gxf
      use Compla, only: zi
      use Coefeq, only: cpgx, cpiup
      use UEpar, only: isupgon
      use Phyvar, only: qe
      integer, intent(in) :: ixs, ixe, iys, iye
      real, intent(in) :: ne(0:nx+1,0:ny+1)
      real, intent(in) :: gpex(0:nx+1,0:ny+1)
      real, intent(in) :: gpondpotx(0:nx+1,0:ny+1)
      real, intent(in) :: pondomfpare_use(0:nx+1,0:ny+1)
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: gpix(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: pondomfpari_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ex(0:nx+1,0:ny+1)
      real, intent(in) :: frici(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: smoc(0:nx+1,0:ny+1,1:nusp)
      integer iy, ix, ix2, ifld
      real nexface, t0

*  -- the electron parallel contribution to smoc
      do iy = iys, iye
         do ix = ixs, ixe
            ix2 = ixp1(ix,iy)
            nexface = 0.5*(ne(ix2,iy)+ne(ix,iy))
            if (nusp-isupgon(1).eq.1) smoc(ix,iy,1)=(( -cpgx*gpex(ix,iy)-
     .                   qe*nexface*gpondpotx(ix,iy) )*rrv(ix,iy)  +
     .                     pondomfpare_use(ix,iy) )*sx(ix,iy)/gxf(ix,iy)
         enddo 
      enddo

*  -- every ion species (note sign change in pondomfpari_use term
*     starting 031722)
      do ifld = 1, nusp  #not nfsp; up only for ifld<=nusp
        if(zi(ifld) > 1.e-20) then  #only ions here
           do iy = iys, iye
             do ix = ixs, ixe
               ix2 = ixp1(ix,iy)
               t0 = - cpiup(ifld)*( gpix(ix,iy,ifld)*rrv(ix,iy) -
     .                                  pondomfpari_use(ix,iy,ifld) )*
     .                                            sx(ix,iy)/gxf(ix,iy)
               if (nusp-isupgon(1) .eq. 1) then  # single ion mom. eq.
                  smoc(ix,iy,1) = smoc(ix,iy,1) + cpgx*t0
               else                # multiple mom. eq., so nusp=nisp
                  t0 = t0 +( qe*zi(ifld)*0.5*( ni(ix2,iy,ifld)+
     .                       ni(ix,iy,ifld) )*ex(ix,iy)*rrv(ix,iy) +
     .                       frici(ix,iy,ifld) )* sx(ix,iy)/gxf(ix,iy)
                  if (ifld <= nusp) smoc(ix,iy,ifld) = 
     .                                      smoc(ix,iy,ifld) + cpgx*t0 
               endif
             end do
           end do
        endif
      end do
      return
      END SUBROUTINE up_src_gradp


      SUBROUTINE up_src_neovis(ixs, ixe, iys, iye, ifld, up, v2cd, v2ce,
     .     visxneo, qipar, q2cd, alfneo, nuii, visvol_v, visvol_q)
c     The neoclassical parallel viscosity of ion species ifld at the
c     velocity cells: visvol_v driven by the particle flux (up and the
c     diamagnetic and ExB parts of v2) and visvol_q driven by the heat
c     flux (qipar, q2cd). At a leg's last cell ixrb(jx) the gradient to
c     the guard cell is a half cell (T447). resmo adds them with
c     cfvisxneov, cfvisxneoq (serial only: exmain refuses them with the
c     parallel RHS). From upvisneo (T482 M5)
c REACH visvol_v <- up x -1:+1 y 0:0 ; v2cd x -1:+1 y 0:0 ; v2ce x -1:+1 y 0:0 ; visxneo x 0:+1 y 0:0
c REACH visvol_q <- qipar x -1:+1 y 0:0 ; q2cd x -1:+1 y 0:0 ; alfneo x 0:+1 y 0:0 ; nuii x 0:+1 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, nxpt
      use Selec, only: ixm1, ixp1
      use Xpoint_indices, only: ixrb
      use Comgeo, only: gx, gxf, rr, rrv, volv
      use RZ_grid_info, only: b12, b32, bsqr
      use Bfield, only: rbfbt
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: v2cd(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: v2ce(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: visxneo(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: qipar(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: q2cd(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: alfneo(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: nuii(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: visvol_v(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: visvol_q(0:nx+1,0:ny+1,1:nisp)
      integer iy, ix, ix1, ix2, jx
      real tempp, tempm, diffp, diffm
      real tqp, tqm, dqp, dqm   # the heat-flux part's own tempp, tempm, diffp, diffm
      logical isplate   # ix is a leg's last cell ixrb(jx), T447
        do iy = iys, iye
          do ix = ixs, ixe
            ix1 = ixp1(ix,iy)
            ix2 = ixm1(ix,iy)
c     At a leg's last cell ixrb(jx) (nx in a single null, also the inner
c     leg of a double null) ix1 is the guard cell: half-cell gradient
c     (T447; before, the test was ix < nx). Not covered: a periodic core
c     (ixpt1 = 0, ixpt2 = nx), where ixrb(1) = nx is an interior cell
            isplate = .false.
            do jx = 1, nxpt
               if (ix == ixrb(jx)) isplate = .true.
            enddo
c     First do the viscosity driven by particle flux            
            tempp = b12(ix1,iy)*( up(ix1,iy,ifld) + 
     .                (v2cd(ix1,iy,ifld)+v2ce(ix1,iy,ifld))*
     .                                       rbfbt(ix1,iy)/rrv(ix1,iy) )
            tempm = b12(ix,iy)*( up(ix,iy,ifld) + 
     .                (v2cd(ix,iy,ifld)+v2ce(ix,iy,ifld))*
     .                                       rbfbt(ix,iy)/rrv(ix,iy) )
            if (.not. isplate) then
              diffp = (visxneo(ix1,iy,ifld)/rr(ix1,iy))*(tempp-tempm)*
     .                                          gx(ix1,iy)/bsqr(ix1,iy)
            else
              diffp = (visxneo(ix1,iy,ifld)/rr(ix1,iy))*(tempp-tempm)*
     .                                       2.*gx(ix,iy)/bsqr(ix1,iy)
            endif
            tempp = tempm
            tempm = b12(ix2,iy)*( up(ix2,iy,ifld) + 
     .               (v2cd(ix2,iy,ifld)+v2ce(ix2,iy,ifld))*
     .                                       rbfbt(ix2,iy)/rrv(ix2,iy) )
            diffm = (visxneo(ix,iy,ifld)/rr(ix,iy))*(tempp-tempm)*
     .                                             gx(ix,iy)/bsqr(ix,iy)
            visvol_v(ix,iy,ifld)=(4./3.)*rrv(ix,iy)*
     .                                 b32(ix,iy)*(diffp-diffm)*
     .                                   gxf(ix,iy)*volv(ix,iy)
c     Now do the viscosity driven by heat flux            
            tqp = b12(ix1,iy)*( qipar(ix1,iy,ifld) + 
     .                   q2cd(ix1,iy,ifld)*rbfbt(ix1,iy)/rrv(ix1,iy) )
            tqm = b12(ix,iy)*( qipar(ix,iy,ifld) + 
     .                   q2cd(ix,iy,ifld)*rbfbt(ix,iy)/rrv(ix,iy) )
            if (.not. isplate) then
              dqp = alfneo(ix1,iy,ifld)*rr(ix1,iy)*(tqp-tqm)*
     .                  gx(ix1,iy) / (nuii(ix1,iy,ifld)*bsqr(ix1,iy))
            else
              dqp = alfneo(ix1,iy,ifld)*rr(ix1,iy)*(tqp-tqm)*
     .                 2.*gx(ix,iy) / (nuii(ix1,iy,ifld)*bsqr(ix1,iy))
            endif
            tqp = tqm
            tqm = b12(ix2,iy)*( qipar(ix2,iy,ifld) + 
     .                   q2cd(ix2,iy,ifld)*rbfbt(ix2,iy)/rrv(ix2,iy) )
            dqm = alfneo(ix,iy,ifld)*rr(ix,iy)*(tqp-tqm)*
     .                   gx(ix,iy) / (nuii(ix,iy,ifld)*bsqr(ix,iy))
            visvol_q(ix,iy,ifld) = rrv(ix,iy)*b32(ix,iy)*
     .                              (dqp-dqm)*gxf(ix,iy)*volv(ix,iy)
          enddo
        enddo
      return
      END SUBROUTINE up_src_neovis


      SUBROUTINE up_fx_nonog(ixs, ixe, iys, iye, ifld, up, visx, visy,
     .     tg, nm, fmixy)
c     Compute y-component fmixy of nonorthogonal diffusive momentum flux
c     (isnonog = 1). The convective component is already added through
c     uu(ix,iy). Average fym, etc in ix to get staggered velocity-grid
c     values fymv, etc. The density-stencil dxnog has to be averaged as
c     well. ifld = 2 (the inertial atoms) is flux limited with flalfvgxy
c     (qfl a local, was the UEpar scratch)
c REACH fmixy <- up x -1:0 y -1:+1 ; visx x 0:0 y 0:0 ; visy x 0:0 y 0:0 ; tg x 0:0 y 0:0 ; nm x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp, nusp
      use Selec, only: ixm1
      use Noggeo, only: fymv, fy0v, fypv, fymxv, fypxv, angfx
      use Comgeo, only: dxnog, gx, gxf, sx
      use Coefeq, only: cfvisxy, isfmixyvis
      use Compla, only: zi, mg
      use UEpar, only: isgxvon, tgmin
      use Phyvar, only: ev
      use Comtra, only: flalfvgxya, flalfvgxy
      use Share, only: cutlo
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: visx(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: visy(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: tg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nm(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fmixy(0:nx+1,0:ny+1,1:nusp)
      integer iy, ix, ix1, ix3, ix5, iy1
      real grdnv, t0, vtn, qfl
      real visfxy   # fmixy's viscosity: visy, or min(visx,visy) for atoms with isfmixyvis = 1 (T423)
      real flxlimplv   # T439
         do iy = iys, iye
            iy1 = max(iy-1,0)
            do ix = ixs, ixe    # ixp1(i5,iy)
               ix1 = ixm1(ix,iy)
               ix3 = ixm1(ix,iy1)
               ix5 = ixm1(ix,iy+1)
               grdnv = (
     .                  fymv (ix,iy,1)*up(ix ,iy1 ,ifld)+
     .                  fy0v (ix,iy,1)*up(ix ,iy  ,ifld)+
     .                  fypv (ix,iy,1)*up(ix ,iy+1,ifld)+
     .                  fymxv(ix,iy,1)*up(ix3,iy1 ,ifld)+
     .                  fypxv(ix,iy,1)*up(ix5,iy+1,ifld)-
     .                  fymv (ix,iy,0)*up(ix3,iy1 ,ifld)-
     .                  fy0v (ix,iy,0)*up(ix1,iy  ,ifld)-
     .                  fypv (ix,iy,0)*up(ix5,iy+1,ifld)-
     .                  fymxv(ix,iy,0)*up(ix ,iy1 ,ifld)-
     .                  fypxv(ix,iy,0)*up(ix ,iy+1,ifld) )*2/
     .                              (dxnog(ix,iy)+dxnog(ix1,iy))
c ...          fmix carries visx, fmixy subtracts the orthogonal part with
c ...          its own coefficient: the sum leaves (visx - visfxy)*du*gx*sx.
c ...          With isfmixyvis = 1 the atoms take min(visx,visy), which
c ...          removes that where visx < visy (the poloidal flux limit;
c ...          up to fmix's vol*gx vs fmixy's mean sx), and scales the
c ...          oblique term grdnv/cos by visx/visy there too (form A, T423)
               visfxy = visy(ix,iy,ifld)
               if (isfmixyvis .eq. 1 .and. zi(ifld) .eq. 0.)
     .            visfxy = min(visx(ix,iy,ifld), visy(ix,iy,ifld))
               if (isgxvon .eq. 0) then
                  fmixy(ix,iy,ifld) = cfvisxy(ifld)*visfxy *
     .              ( grdnv/cos(0.5*(angfx(ix1,iy)+angfx(ix,iy))) -
     .               (up(ix,iy,ifld) - up(ix1,iy,ifld))*gx(ix,iy) ) *
     .              0.5*(sx(ix1,iy)+sx(ix,iy))
               elseif (isgxvon .eq. 1) then
                  fmixy(ix,iy,ifld) = cfvisxy(ifld)*visfxy *
     .              ( grdnv/cos(0.5*(angfx(ix1,iy)+angfx(ix,iy))) -
     .               (up(ix,iy,ifld) - up(ix1,iy,ifld))*
     .                     ( 2*gxf(ix,iy)*gxf(ix1,iy) /
     .                        (gxf(ix,iy)+gxf(ix1,iy)) ) ) *
     .                     0.5*(sx(ix1,iy)+sx(ix,iy))
               endif
c...  Now flux limit with flalfvgxy if ifld=2
               if (ifld==2) then
                 t0 = max(tg(ix,iy,1),tgmin*ev)
                 vtn = sqrt(t0/mg(1))
                 qfl = flxlimplv(ix,iy,flalfvgxya(ix),flalfvgxy)*0.5*
     .                     (sx(ix,iy)+sx(ix1,iy))*vtn**2*
     .                                        nm(ix,iy,ifld) + cutlo
                 fmixy(ix,iy,ifld) = fmixy(ix,iy,ifld) /
     .                             sqrt(1+(fmixy(ix,iy,ifld)/qfl)**2)
               endif

            end do
        end do
      return
      END SUBROUTINE up_fx_nonog

      SUBROUTINE calc_plasma_momentum_residuals
c     Stage 33 (T482 M6-M7): the up residual resmo of every species with a
c     momentum equation, assembled on the staggered velocity cells in
c     today's order: the sources (up_asm_src; the inertial atoms' row is
c     an overwrite), the ion-atom momentum exchange of both slots
c     (xp_mom_ia), then per species the flux divergence (up_asm_div) and
c     the old B2 ion-ion friction (xp_fric_ii, isofric = 1)
c STAGE 33 OUT resmo,fricnrl,w0,w2 IN smoc,smov,up,ng,tg,nucx,uesor_up,msor,msorxr,volmsor,visvol_v,visvol_q,ni,nucxi,nueli,ti,nuiz,nurc,nm,fmixy,fmix,fmiy,fmgx_ue,fmgy_ue,loglambda
      IMPLICIT NONE
      Use(Selec)
      Use(Compla)
      Use(UEpar)
      Use(Rhsides)
      Use(MCN_sources)
      Use(Conduc)
      Use(Volsrc)
      Use(Dim)
      Use(Comflo)
      Use(Cfric)
      Use(Wkspace)
      integer ifld
      logical doion, doatom   # xp_mom_ia's two sides: the ion (1) and atom (iigsp) equations are on

      do ifld = 1, nusp
         if(isupon(ifld) .ne. 0)
     .      call up_asm_src(i2omp, i5omp, j2omp, j5omp, ifld, smoc, smov,
     .           up, ng, tg, nucx, uesor_up, msor, msorxr, volmsor,
     .           visvol_v, visvol_q, ni, nucxi, nueli, ti, resmo)
      end do

c  -- The ion-atom momentum exchange by CX, ionization and recombination
c     (isupgon(1) = 1): the ion side into resmo(,,1), the atom side into
c     resmo(,,iigsp), each where its equation is on
      if (isupgon(1) .eq. 1) then
         doion = isupon(1) .ne. 0
         doatom = isupon(iigsp) .ne. 0 .and. iigsp .ne. 1 .and.
     .            iigsp .le. nusp
         call xp_mom_ia(i2omp, i5omp, j2omp, j5omp, doion, doatom, nucx,
     .        nuiz, nurc, nm, up, resmo)
      endif

      do ifld = 1, nusp
      if(isupon(ifld) .ne. 0) then
         call up_asm_div(i2omp, i5omp, j2omp, j5omp, ifld, fmixy, fmix,
     .        fmiy, fmgx_ue, fmgy_ue, ni, ti, resmo)
c  -- Include frictional drag in parallel flow here if isofric=1; otherwise
c  -- it is included in frici from mombal or mombalni
        if (isofric.eq.1 .and. nusp .gt.1)
     .     call xp_fric_ii(i1omp, i5omp, i6omp, j1, j6, ifld, ni, up, ti,
     .          loglambda, w0, w2, resmo, fricnrl)
      end if
      end do

      END SUBROUTINE calc_plasma_momentum_residuals


      SUBROUTINE up_asm_src(ixs, ixe, iys, iye, ifld, smoc, smov, up, ng,
     .     tg, nucx, uesor_up, msor, msorxr, volmsor, visvol_v, visvol_q,
     .     ni, nucxi, nueli, ti, resmo)
c     The sources of the up residual of species ifld at the velocity cells
c     (the first write of resmo in a call): charged ions get smoc, smov*up,
c     the diffusive-neutral CX losses (cngmom, cmwall), the MC and user
c     sources, the charge-state chain's msor, msorxr, the neoclassical
c     viscosity and, for impurities (ifld > nhsp), the drag on the cold
c     impurity neutrals (cfupimpg); the inertial atoms' row (iigsp) is
c     overwritten with their MC source and pressure gradient, and
c     xp_mom_ia adds their exchange with the ions next (dp1 a local, was
c     the UEpar scratch)
c REACH resmo <- smoc x 0:0 y 0:0 ; smov x 0:0 y 0:0 ; up x 0:0 y 0:0 ; ng x 0:+1 y 0:0 ; tg x 0:+1 y 0:0 ; nucx x 0:+1 y 0:0 ; uesor_up x 0:0 y 0:0
c REACH resmo <- msor x 0:0 y 0:0 ; msorxr x 0:0 y 0:0 ; volmsor x 0:0 y 0:0 ; visvol_v x 0:0 y 0:0 ; visvol_q x 0:0 y 0:0
c REACH resmo <- ni x 0:+1 y 0:0 ; nucxi x 0:+1 y 0:0 ; nueli x 0:+1 y 0:0 ; ti x 0:+1 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp, nusp, nhsp
      use Selec, only: ixp1
      use Comgeo, only: sx, rrv, volv
      use Compla, only: zi, mi
      use UEpar, only: isupgon, iigsp
      use Coefeq, only: cngmom, fac2sp, cfneut, cmwall, cmneut, cfmsor
      use Coefeq, only: cfvisxneov, cfvisxneoq, cfupimpg, cpgx, cftiexclg
      use MCN_sources, only: cfneutsor_mi, cmneutsor_mi
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(in) :: smoc(0:nx+1,0:ny+1,1:nusp)
      real, intent(in) :: smov(0:nx+1,0:ny+1,1:nusp)
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: tg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nucx(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: uesor_up(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: msor(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: msorxr(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: volmsor(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: visvol_v(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: visvol_q(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: nucxi(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: nueli(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ti(0:nx+1,0:ny+1)
      real, intent(inout) :: resmo(0:nx+1,0:ny+1,1:nusp)
      integer iy, ix, ix2
      real dp1
         do iy = iys, iye
            do ix = ixs, ixe
               ix2 = ixp1(ix,iy)
c ... Reset for every species of the loop, before the charge test: a zi = 0
c     slot with isupgon(1) = 0 was never reset and its later additions
c     accumulated over RHS calls (T146, T422)
               resmo(ix,iy,ifld) = 0.
               if (zi(ifld) .ne. 0) then  # additions only for charged ions
                  dp1 =  cngmom(ifld)*(1/fac2sp)*
     .                      ( ng(ix2,iy,1)*tg(ix2,iy,1)-
     .                        ng(ix ,iy,1)*tg(ix ,iy,1) ) 
                  resmo(ix,iy,ifld) = 
     .                  smoc(ix,iy,ifld)
     .                + smov(ix,iy,ifld) * up(ix,iy,ifld)
     .                - cfneut * cfneutsor_mi * sx(ix,iy) * rrv(ix,iy) * dp1
     .                - cfneut * cfneutsor_mi * cmwall(ifld)*0.5*(ng(ix,iy,1)+ng(ix2,iy,1))
     .                      * mi(ifld)*up(ix,iy,ifld)*0.5
     .                      *(nucx(ix,iy,1)+nucx(ix2,iy,1))*volv(ix,iy)
     .                + cmneut * cmneutsor_mi * uesor_up(ix,iy,ifld)
     .                + cfmsor*(msor(ix,iy,ifld) + msorxr(ix,iy,ifld)) #### IJ 2017: needs *cfneut for multi-charge state ions & MC neutrals?
     .                + volmsor(ix,iy,ifld)
     .                + cfvisxneov*visvol_v(ix,iy,ifld)
     .                + cfvisxneoq*visvol_q(ix,iy,ifld)
c  Add drag with cold, stationary impurity neutrals
                  if (ifld > nhsp) then
                    resmo(ix,iy,ifld) = resmo(ix,iy,ifld) - cfupimpg*
     .                    0.25*mi(ifld)*(ni(ix,iy,ifld)+ni(ix2,iy,ifld))*
     .                     ( nucxi(ix,iy,ifld)+nucxi(ix2,iy,ifld)+
     .                       nueli(ix,iy,ifld)+nueli(ix2,iy,ifld) )*
     .                       up(ix,iy,ifld)*volv(ix,iy)
                  endif
               endif

c     If we are solving the parallel neutral mom eq. we need different/addtnl
c     source terms. Beware that cngmom and cmwall should be zero so that the
c     main ions do not get coupled twice to the neutrals!
c     Assumes the neutrals have index iigsp and corresponding ions index 1.
c     The neutral species' own sources overwrite its row here; the CX,
c     ionization and recombination exchange with the main ions (both
c     sides) follows in xp_mom_ia, after every species' sources (T482 M6)
               if (isupgon(1) .eq. 1 .and. ifld .eq. iigsp .and.
     .             ifld .ne. 1) then
                      resmo(ix,iy,iigsp) =   # TR resmo(ix,iy,ifld) #IJ 2016
     .                    - cmneut * cmneutsor_mi * uesor_up(ix,iy,1)
     .                    -sx(ix,iy) * rrv(ix,iy) * 
     .                       cpgx*( cftiexclg*(ni(ix2,iy,iigsp)*ti(ix2,iy)-
     .                                ni(ix,iy,iigsp)*ti(ix,iy))+
     .                              (1.0-cftiexclg)*
     .                               (ni(ix2,iy,iigsp)*tg(ix2,iy,1)-
     .                                ni(ix,iy,iigsp)*tg(ix,iy,1)) )
               endif
            end do
        end do
      return
      END SUBROUTINE up_asm_src


      SUBROUTINE up_asm_div(ixs, ixe, iys, iye, ifld, fmixy, fmix, fmiy,
     .     fmgx_ue, fmgy_ue, ni, ti, resmo)
c     The momentum-flux divergence of the up residual of species ifld on
c     the staggered velocity cells: the non-orthogonal fmixy (isnonog = 1),
c     then fmix and fmiy. Charged ions take div_ucell; the inertial atoms
c     carry cfneutdiv*cfneutdiv_fmg and, with cmneutdiv_fmg /= 0, the MC
c     neutral fluxes fmgx_ue, fmgy_ue (times cmneutdiv*cmneutdiv_fmg)
c REACH resmo <- fmix x 0:+1 y 0:0 ; fmiy x 0:0 y -1:0
c REACH resmo <- fmixy x 0:+1 y 0:0 if isnonog == 1
c REACH resmo <- fmgx_ue x 0:+1 y 0:0 ; fmgy_ue x 0:0 y -1:0 ; ni x 0:0 y 0:0 ; ti x 0:0 y 0:0 if cmneutdiv_fmg != 0
      implicit none
      use Dim, only: nx, ny, nisp, nusp
      use MCN_dim, only: nfl
      use Selec, only: ixp1
      use Share, only: isnonog
      use Compla, only: zi
      use Comtra, only: fluxfacy
      use MCN_sources, only: cfneutdiv, cfneutdiv_fmg, cmneutdiv
      use MCN_sources, only: cmneutdiv_fmg
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(in) :: fmixy(0:nx+1,0:ny+1,1:nusp)
      real, intent(in) :: fmix(0:nx+1,0:ny+1,1:nusp)
      real, intent(in) :: fmiy(0:nx+1,0:ny+1,1:nusp)
      real, intent(in) :: fmgx_ue(0:nx+1,0:ny+1,1:nfl)
      real, intent(in) :: fmgy_ue(0:nx+1,0:ny+1,1:nfl)
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ti(0:nx+1,0:ny+1)
      real, intent(inout) :: resmo(0:nx+1,0:ny+1,1:nusp)
      integer iy, ix, ix2, jfld
c ... IJ 2016: the divergence depends on whether ifld is an ion or a neutral
      if (zi(ifld) > 1.e-20) then
         if (isnonog.eq.1) then
            do iy = iys, iye
               do ix = ixs, ixe
                  ix2 = ixp1(ix,iy)
                    resmo(ix,iy,ifld) = resmo(ix,iy,ifld)
     .                 + (fmixy(ix2,iy,ifld) - fmixy(ix,iy,ifld))
                end do
            end do
         endif
         call div_ucell(ixs, ixe, iys, iye, fluxfacy,
     .        fmix(0:nx+1,0:ny+1,ifld), fmiy(0:nx+1,0:ny+1,ifld),
     .        resmo(0:nx+1,0:ny+1,ifld))
      else
c ... IJ 2016/10/10 use cfneutdiv_fmg multiplier for neutrals to control
c     the fraction of momentum to add
         if (isnonog.eq.1) then
            do iy = iys, iye
               do ix = ixs, ixe
                  ix2 = ixp1(ix,iy)
                    resmo(ix,iy,ifld) = resmo(ix,iy,ifld)
     .                 + cfneutdiv*cfneutdiv_fmg*(fmixy(ix2,iy,ifld) - fmixy(ix,iy,ifld))
c***	IJ 2017/09/21: Need to add similar fmgxy calculation for MC neutrals on nonorthogonal mesh *** 
                end do
            end do
         endif
         do iy = iys, iye
            do ix = ixs, ixe
               ix2 = ixp1(ix,iy)
                 resmo(ix,iy,ifld) = resmo(ix,iy,ifld)
     .                      - cfneutdiv*cfneutdiv_fmg*(fmix(ix2,iy,ifld) - fmix(ix,iy  ,ifld)
     .                        + fluxfacy*(fmiy(ix ,iy,ifld) - fmiy(ix,iy-1,ifld)) )
                 if(cmneutdiv_fmg .ne. 0.0) then 
                    jfld=1
                    resmo(ix,iy,ifld) = resmo(ix,iy,ifld)
     .                    - cmneutdiv*cmneutdiv_fmg*( (fmgx_ue(ix2,iy,jfld) - fmgx_ue(ix,iy  ,jfld))
     .                        + fluxfacy*(fmgy_ue(ix ,iy,jfld) - fmgy_ue(ix,iy-1,jfld)) )
     .                        * (ni(ix,iy,ifld)*ti(ix,iy))/(ni(ix,iy,ifld)*ti(ix,iy))
                 endif
            end do
         end do
      endif
      return
      END SUBROUTINE up_asm_div


      SUBROUTINE xp_mom_ia(ixs, ixe, iys, iye, doion, doatom, nucx, nuiz,
     .     nurc, nm, up, resmo)
c     The momentum exchange of the main ions (1) and the inertial atoms
c     (iigsp) by charge exchange (cfupcx), ionization and recombination,
c     at the velocity cells: a pair, both sides here, each with today's
c     own expression. The ion side carries cfneut*cfneutsor_mi, the atom
c     side neither (interface-layer.md § 11). The atom side completes the
c     overwrite of resmo(,,iigsp) that calc_plasma_momentum_residuals
c     starts. doion, doatom: the ion and atom up equations are on
c REACH resmo <- nucx x 0:+1 y 0:0 ; nuiz x 0:+1 y 0:0 ; nurc x 0:+1 y 0:0 ; nm x 0:+1 y 0:0 ; up x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp, nusp
      use Selec, only: ixp1
      use Comgeo, only: volv
      use Coefeq, only: cfneut, cfupcx
      use MCN_sources, only: cfneutsor_mi
      use UEpar, only: iigsp
      integer, intent(in) :: ixs, ixe, iys, iye
      logical, intent(in) :: doion, doatom
      real, intent(in) :: nucx(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nurc(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nm(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: resmo(0:nx+1,0:ny+1,1:nusp)
      integer iy, ix, ix2
      if (doion) then
         do iy = iys, iye
            do ix = ixs, ixe
               ix2 = ixp1(ix,iy)
c     The main ions, momentum coupling:
                     resmo(ix,iy,1) = resmo(ix,iy,1)
     .                   + cfneut * cfneutsor_mi * cfupcx*0.25*volv(ix,iy)*
     .                       (nucx(ix,iy,1)+nucx(ix2,iy,1))*
     .                       (nm(ix,iy,iigsp)+nm(ix2,iy,iigsp))*
     .                       (up(ix,iy,iigsp)-up(ix,iy,1))
     .                   + cfneut * cfneutsor_mi * 0.25*volv(ix,iy)*
     .                       (  (nuiz(ix,iy,1)+nuiz(ix2,iy,1))*
     .                          (nm(ix,iy,iigsp)+nm(ix2,iy,iigsp))*
     .                          up(ix,iy,iigsp)
     .                        - (nurc(ix,iy,1)+nurc(ix2,iy,1))*
     .                          (nm(ix,iy,1)+nm(ix2,iy,1))*up(ix,iy,1)
     .                       )
            end do
         end do
      endif
      if (doatom) then
         do iy = iys, iye
            do ix = ixs, ixe
               ix2 = ixp1(ix,iy)
c     The neutral species, momentum coupling:
                      resmo(ix,iy,iigsp) = resmo(ix,iy,iigsp)
     .                    -cfupcx*0.25*volv(ix,iy)*
     .                       (nucx(ix,iy,1)+nucx(ix2,iy,1))*
     .                       (nm(ix,iy,iigsp)+nm(ix2,iy,iigsp))*
     .                       (up(ix,iy,iigsp)-up(ix,iy,1))
     .                    -0.25*volv(ix,iy)*(
     .                       (nuiz(ix,iy,1)+nuiz(ix2,iy,1))*
     .                       (nm(ix,iy,iigsp)+nm(ix2,iy,iigsp))*
     .                                            up(ix,iy,iigsp)
     .                       -(nurc(ix,iy,1)+nurc(ix2,iy,1))*
     .                       (nm(ix,iy,1)+nm(ix2,iy,1))*up(ix,iy,1) )
            end do
         end do
      endif
      return
      END SUBROUTINE xp_mom_ia


      SUBROUTINE xp_fric_ii(ixs, ixe, ixw, iys, iye, ifld, ni, up, ti,
     .     loglambda, w0, w2, resmo, fricnrl)
c     The old B2 ion-ion friction (isofric = 1) on species ifld from every
c     other momentum species jfld, in jfld order (today's per-species
c     evaluation: each pair is computed once from each side), into resmo
c     and the diagnostic fricnrl ~ ni*mi*nu*(up_j-up_i); w0 accumulates
c     the friction coefficient, w2 = vol*ti**(-1.5) (work arrays, set on
c     ixs..ixw). The coupling runs on ixs..ixe, iys..iye
c REACH resmo <- ni x 0:+1 y 0:0 ; ti x 0:+1 y 0:0 ; loglambda x 0:0 y 0:0 ; up x 0:0 y 0:0
c REACH fricnrl <- ni x 0:+1 y 0:0 ; ti x 0:+1 y 0:0 ; loglambda x 0:0 y 0:0 ; up x 0:0 y 0:0
c REACH w0 <- ni x 0:+1 y 0:0 ; ti x 0:+1 y 0:0 ; loglambda x 0:0 y 0:0
c REACH w2 <- ti x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, nusp
      use Selec, only: ixp1
      use Comgeo, only: vol
      use Compla, only: zi, mi
      use Phyvar, only: qe, pi, eps0
      integer, intent(in) :: ixs, ixe, ixw, iys, iye, ifld
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ti(0:nx+1,0:ny+1)
      real, intent(in) :: loglambda(0:nx+1,0:ny+1)
      real, intent(inout) :: w0(0:nx+1,0:ny+1)
      real, intent(inout) :: w2(0:nx+1,0:ny+1)
      real, intent(inout) :: resmo(0:nx+1,0:ny+1,1:nusp)
      real, intent(inout) :: fricnrl(0:nx+1,0:ny+1,1:nusp)
      integer iy, ix, ix2, jfld
      real awoll, t0, t1, awll, tv
*  -- w0 now accumulates friction coefficient --
*     -- set w2 = vol*ti**(-1.5) --
         do iy = iys, iye
           do ix = ixs, ixw
             fricnrl(ix,iy,ifld) = 0.  #diagnostic ~ ni*mi*nu*(up1-up2)
             w0(ix,iy) = 0.0e0
             w2(ix,iy) = vol(ix,iy) / (ti(ix,iy)*sqrt(ti(ix,iy)))
           enddo
         enddo

*  -- consider all other species --

         do jfld = 1, nusp
           if (jfld .ne. ifld) then
*     -- common factor in collision frequency --
             awoll = zi(ifld)**2 * zi(jfld)**2 *
     .            (qe**4/(12*pi**2*eps0**2)) *
     .            sqrt (2*pi*mi(ifld)*mi(jfld)/(mi(ifld)+mi(jfld)))

*     -- frictional coupling --
             do iy = iys, iye
               do ix = ixs, ixe
                 ix2 = ixp1(ix,iy)
                 t0 = ni(ix,iy,ifld) * ni(ix,iy,jfld) * w2(ix,iy)
                 t1 = ni(ix2,iy,ifld)*ni(ix2,iy,jfld)*w2(ix2,iy)
                 awll = awoll*loglambda(ix,iy)
                 tv  = awll*(t0+t1)/2
                 resmo(ix,iy,ifld) = resmo(ix,iy,ifld) +
     .                        tv * (up(ix,iy,jfld)-up(ix,iy,ifld))
                 fricnrl(ix,iy,ifld) = fricnrl(ix,iy,ifld) +
     .                tv*(up(ix,iy,jfld)-up(ix,iy,ifld))/vol(ix,iy)
                 w0(ix,iy) = w0(ix,iy) - tv
               enddo
             enddo
           endif
         enddo
      return
      END SUBROUTINE xp_fric_ii


      SUBROUTINE calc_friction(xc)
c     Stage 12 (T482 M2): by the kernels below in today's order, the
c     electron-ion friction of isimpon < 5 (xp_fric_ei), the parallel E
c     field ex of isphion = 0 (co_ex), the reduced-ion force balance and
c     the ion velocities upi, uup per x face (up_cf_mombal or
c     up_cf_mombalni, then up_cf_upi) on the face list below, the plate
c     faces of a local evaluation (bc_up_pl_fric), the ion face
c     velocities uu, uz (up_cf_uu) and the impurity Bohm velocities
c     (up_cf_impbohm). xc enters only through the face list (§ 2.3 H2).
c STAGE 12 OUT frice,frici,ex,fqp,upe,upi,uup,upifmb,uu,uz IN ne,te,ti,ni,ng,up,pri,zeff,gtex,gtix,gpex,gpix,gpondpotx,phi,loglambda,netap,fqp,ex,v2,vytan,v2ce,v2cd
      IMPLICIT NONE
      Use(Imprad)
      Use(Selec)
      Use(Compla)
      Use(Comgeo)
      Use(Gradients)
      Use(Share)
      Use(Phyvar)
      Use(Comtra)
      Use(Cfric)
      Use(Poten)
      Use(Coefeq)
      Use(Comflo)
      Use(Dim)
      Use(UEpar)
      Use(Xpoint_indices)
      Use(Indices_domain_dcl)
      Use(Timing)
      Use(Bfield)
      Use(Bcond)
      Use(Jacobian_restore)
      Use(Conduc)
      integer xc
      integer iy, ix, jx, ifld, k, is, nfc
      integer ifc(3,(nx+3)*(ny+2))
      real cutlo3, tsimp
      real tick
      cutlo3 = cutlo**0.3

c ... Calc friction forces from Braginskii; no individ chg-states;isimpon < 5.
      if (isimpon < 5)
     .   call xp_fric_ei(i1omp, i6omp, j1omp1, j6omp, ne, te, gtex,
     .        fqp, netap, frice, frici)

c ... For use within subroutine mombal, the poloidal electric field is
c     calculated from || Ohms law if isphion = 0.  This field is not
c     intended for use in computing cross-field drifts, so a test of
c     cfyef is included. Both isphiofft=0 or 1 cases included in one loop
      if (isphion .eq. 0)
     .   call co_ex(i1omp, i6omp, iys1, iyf6, ne, te, gtex, gpex,
     .        gpondpotx, phi, ex)

c ... The x faces (left cell, right cell, row) of the force balance and
c ... the ion velocities upi, uup, in today's order: per row of the
c ... window, in a local evaluation with xc > 0 first the face left of
c ... xc, (ixm1(xc,iy), xc), then the faces ixs1 .. min(ixf6, nx+1-ixmxbcl)
      nfc = 0
      do iy = iys1, iyf6
         if (xc .gt. 0) then
            nfc = nfc + 1
            ifc(1,nfc) = ixm1(xc,iy)
            ifc(2,nfc) = xc
            ifc(3,nfc) = iy
         endif
         do ix = ixs1, min(ixf6, nx+1-ixmxbcl)
            nfc = nfc + 1
            ifc(1,nfc) = ix
            ifc(2,nfc) = ixp1(ix,iy)
            ifc(3,nfc) = iy
         enddo
      enddo

c ... Per face: mombal if it is providing parallel flow (isimpon = 5,
c     Hirshman's reduced-ion approx.) or mombalni (6, 7: force balance
c     without inertia), then the poloidal projection of the parallel flow
      if (isimpon .eq. 5) then
         do k = 1, nfc
            if (istimingon .eq. 1) tsimp = tick()
            call up_cf_mombal(ifc(1,k), ifc(2,k), ifc(3,k), ne, te, ti,
     .           ni, ng, up, pri, gtex, gtix, gpex, gpix, ex, loglambda,
     .           fqp, frice, frici, upe, upi, upifmb)
            if (istimingon .eq. 1) call timimpfj (tsimp, xc)
            call up_cf_upi(ifc(1,k), ifc(3,k), cutlo3, up, upi, uup)
         enddo
      elseif (isimpon .eq. 6 .or. isimpon .eq. 7) then
         do k = 1, nfc
            if (istimingon .eq. 1) tsimp = tick()
            call up_cf_mombalni(ifc(1,k), ifc(2,k), ifc(3,k), ne, te,
     .           ti, ni, up, pri, zeff, gtex, gtix, gpex, gpix, ex,
     .           loglambda, netap, fqp, frice, frici, upe, upi)
            if (istimingon .eq. 1) call timimpfj (tsimp, xc)
            call up_cf_upi(ifc(1,k), ifc(3,k), cutlo3, up, upi, uup)
         enddo
      else
         do k = 1, nfc
            call up_cf_upi(ifc(1,k), ifc(3,k), cutlo3, up, upi, uup)
         enddo
      endif

c ... In a local (Jacobian) evaluation, also the plate faces inside the
c ... window, rows yc-1 .. yc+1, stored by jacobian_store_momentum: their
c ... frice holds the fqp term, and fqp at a plate face is recomputed over
c ... the window (T291). jacobian_reset restores them.
      if (xc .ge. 0 .and. (isimpon .eq. 6 .or. isimpon .eq. 7)) then
         do jx = 1, nxptmx
            do is = 1, 2
               do k = 1, 3
                  if (isplfo(k,is,jx) .eq. 1) call bc_up_pl_fric(
     .                 ixplfo(k,is,jx), iyplfo(k,is,jx), cutlo3, ne, te,
     .                 ti, ni, up, pri, zeff, gtex, gtix, gpex, gpix, ex,
     .                 loglambda, netap, fqp, frice, frici, upe, upi, uup)
               enddo
            enddo
         enddo
      endif

c ... Add contributions to poloidal velocity from cross-field drifts
c     to those from parallel flow (i1 > 0: also the face left of i1)
      do ifld = 1, nfsp
         call up_cf_uu(i1momp, i6pomp, j1omp1, j6omp, i1, ifld, uup, v2,
     .        vytan, ni, v2ce, v2cd, uu, uz)
      enddo

c...  If upi not from full ||mom eq (e.g.,isimpon=6), set impurity
c...  uu(ixrb,,) & upi(ixrb,,) via generalized Bohm cond.
      if (isimpon > 0)
     .   call up_cf_impbohm(j1omp1, j6omp, te, ti, v2ce, vytan, uu, upi)

      END SUBROUTINE calc_friction


      SUBROUTINE xp_fric_ei(ixs, ixe, iys, iye, ne, te, gtex, fqp,
     .     netap, frice, frici)
c     The Braginskii electron-ion friction at the x faces, no individual
c     charge states (isimpon < 5): frice and its counterpart frici = -frice
c     (both halves on species 1 and 2 with fac2sp > 1.1 and nusp = 2)
c REACH frice <- ne x 0:+1 y 0:0 ; te x 0:0 y 0:0 ; gtex x 0:0 y 0:0 ; fqp x 0:0 y 0:0 ; netap x 0:0 y 0:0
c REACH frici <- ne x 0:+1 y 0:0 ; te x 0:0 y 0:0 ; gtex x 0:0 y 0:0 ; fqp x 0:0 y 0:0 ; netap x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, nusp
      use Selec, only: ixp1
      use Comgeo, only: rrv, lcone, sx
      use Phyvar, only: ev, qe
      use Share, only: cutlo
      use Comtra, only: flalftf
      use Poten, only: cthe
      use Coefeq, only: fac2sp, cfnetap
      integer, intent(in) :: ixs, ixe, iys, iye
      real, intent(in) :: ne(0:nx+1,0:ny+1)
      real, intent(in) :: te(0:nx+1,0:ny+1)
      real, intent(in) :: gtex(0:nx+1,0:ny+1)
      real, intent(in) :: fqp(0:nx+1,0:ny+1)
      real, intent(in) :: netap(0:nx+1,0:ny+1)
      real, intent(inout) :: frice(0:nx+1,0:ny+1)
      real, intent(inout) :: frici(0:nx+1,0:ny+1,1:nisp)
      integer iy, ix, ix2
      real nbarx, ltmax, lmfpe, flxlimf
         do iy = iys, iye
            do ix = ixs, ixe
               ix2 = ixp1(ix,iy)
               nbarx = 0.5*(ne(ix,iy)+ne(ix2,iy))
               ltmax = min( abs(te(ix,iy)/(rrv(ix,iy)*gtex(ix,iy) + cutlo)),
     .                   lcone(ix,iy) )
               lmfpe = 2e16*(te(ix,iy)/ev)**2/ne(ix,iy)
               flxlimf = flalftf*ltmax/(flalftf*ltmax + lmfpe)
               frice(ix,iy) = -cthe*flxlimf*nbarx*rrv(ix,iy)*gtex(ix,iy) +
     .                  cfnetap*qe*netap(ix,iy)*fqp(ix,iy)/sx(ix,iy)
               frici(ix,iy,1) = - frice(ix,iy)
               if (fac2sp .gt. 1.1 .and. nusp .eq. 2) then
                  frici(ix,iy,1) = - frice(ix,iy)/fac2sp
                  frici(ix,iy,2) = - frice(ix,iy)/fac2sp
               endif
            enddo
         enddo
      return
      END SUBROUTINE xp_fric_ei


      SUBROUTINE co_ex(ixs, ixe, iys, iye, ne, te, gtex, gpex,
     .     gpondpotx, phi, ex)
c     The poloidal electric field ex from parallel Ohm's law (isphion = 0,
c     isphiofft = 0) or from phi (isphiofft = 1) at the x faces; at a
c     plate face (ixlb, or ixrb not closed) the gradients and densities are
c     those of the face next to it inside (ix1 = ixlb+1, ixrb-1)
c     (the x boxes -1:+2 are the plate shift; elsewhere they are 0:+1)
c REACH ex <- ne x -1:+2 y 0:0 ; te x 0:0 y 0:0 ; gtex x -1:+1 y 0:0 ; gpex x -1:+1 y 0:0 ; gpondpotx x 0:0 y 0:0
c REACH ex <- phi x -1:+2 y 0:0 if isphiofft == 1
      implicit none
      use Dim, only: nx, ny, nxpt
      use Selec, only: ixp1
      use Comgeo, only: rrv, lcone, gxf
      use Phyvar, only: ev, qe
      use Share, only: cutlo
      use Comtra, only: flalftf
      use Poten, only: cthe
      use UEpar, only: isphiofft
      use Conduc, only: pondomfpare_use
      use Xpoint_indices, only: ixlb, ixrb
      use Indices_domain_dcl, only: ixmnbcl, ixmxbcl
      integer, intent(in) :: ixs, ixe, iys, iye
      real, intent(in) :: ne(0:nx+1,0:ny+1)
      real, intent(in) :: te(0:nx+1,0:ny+1)
      real, intent(in) :: gtex(0:nx+1,0:ny+1)
      real, intent(in) :: gpex(0:nx+1,0:ny+1)
      real, intent(in) :: gpondpotx(0:nx+1,0:ny+1)
      real, intent(in) :: phi(0:nx+1,0:ny+1)
      real, intent(inout) :: ex(0:nx+1,0:ny+1)
      integer iy, ix, ix1, ix2, jx
      real ltmax, lmfpe, flxlimf, nexface
      logical closed_face
         do iy = iys, iye
            do ix = ixs, ixe
               ix1 = ix
               do jx = 1, nxpt
                 if (ix==ixlb(jx) .and. ixmnbcl==1) then
                   ix1 = ixlb(jx) + 1
                 elseif (ix==ixrb(jx) .and. ixmxbcl==1 .and.
     .                   .not. closed_face(ix,iy)) then   # T413 S16
                   ix1 = ixrb(jx) - 1
                 endif
               enddo
               ix2 = ixp1(ix1,iy)
               ltmax = min( abs(te(ix,iy)/(rrv(ix,iy)*gtex(ix,iy) + cutlo)),
     .                   lcone(ix,iy) )
               lmfpe = 2e16*(te(ix,iy)/ev)**2/ne(ix,iy)
               flxlimf = flalftf*ltmax/(flalftf*ltmax + lmfpe)
               nexface = 0.5*(ne(ix2,iy)+ne(ix1,iy))
               ex(ix,iy) = (1 - isphiofft) * (
     .                                     -( gpex(ix1,iy)/nexface +
     .                                cthe*flxlimf*gtex(ix1,iy) )/qe -
     .                                              gpondpotx(ix,iy) +
     .                 pondomfpare_use(ix,iy)/(qe*rrv(ix,iy)*nexface) ) +
     .                      isphiofft * (
     .                            (phi(ix1,iy)-phi(ix2,iy))*gxf(ix1,iy) )
            enddo
         enddo
      return
      END SUBROUTINE co_ex


      SUBROUTINE up_cf_upi(ix, iy, cutlo3, up, upi, uup)
c     The ion velocities at the x face (ix, iy) after the force balance:
c     upi = up for the species with a momentum equation; for the others
c     at a plate face (ixlb, or ixrb not closed) the impurity velocity
c     relaxed to the hydrogen one; uup the poloidal projection rrv*upi
c     (upi on entry: the force balance of the same face, or the last
c     call's value without one)
c REACH upi <- up x 0:0 y 0:0
c REACH uup <- up x 0:0 y 0:0 ; upi x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, nusp, nfsp, nxpt
      use Compla, only: zi
      use Comgeo, only: rrv
      use Xpoint_indices, only: ixlb, ixrb
      use Indices_domain_dcl, only: ixmnbcl, ixmxbcl
      integer, intent(in) :: ix, iy
      real, intent(in) :: cutlo3
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: upi(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: uup(0:nx+1,0:ny+1,1:nisp)
      integer ifld, jx
      real argx
      logical closed_face
            do ifld = 1, nfsp
               if (ifld .le. nusp) then
                 upi(ix,iy,ifld) = up(ix,iy,ifld)
               else
                 do jx = 1, nxpt
                    if ( (ix==ixlb(jx).and.ixmnbcl==1) .or.
     .                   (ix==ixrb(jx).and.ixmxbcl==1 .and.
     .                    .not. closed_face(ix,iy)) ) then   # T413 S16
                       # constrain boundary velocity
                       if (zi(ifld) .gt. 1.e-10) then
                          argx = abs((2-2*upi(ix,iy,ifld)/
     .                                     (upi(ix,iy,1)+cutlo3))**3)
                          argx = min(20., argx)
                          upi(ix,iy,ifld) = upi(ix,iy,1) +
     .                         (upi(ix,iy,ifld)-upi(ix,iy,1))*exp(-argx)
                       endif  # end if-test on zi
                    endif  # end if-test on ix
                 enddo  # end do-loop over nxpt mesh regions
               endif
               uup(ix,iy,ifld) = rrv(ix,iy)*upi(ix,iy,ifld)
            enddo
      return
      END SUBROUTINE up_cf_upi


      SUBROUTINE bc_up_pl_fric(ix, iy, cutlo3, ne, te, ti, ni, up, pri,
     .     zeff, gtex, gtix, gpex, gpix, ex, loglambda, netap, fqp,
     .     frice, frici, upe, upi, uup)
c ... The force-balance friction (mombalni) and the ion velocities upi, uup
c ... at one plate face, as calc_friction's face loop computes them; used
c ... only for the stored plate faces of a local evaluation (T291; was
c ... friction_plate_face)
      implicit none
      use Dim, only: nx, ny, nisp
      use Selec, only: ixp1
      integer, intent(in) :: ix, iy
      real, intent(in) :: cutlo3
      real, intent(in) :: ne(0:nx+1,0:ny+1)
      real, intent(in) :: te(0:nx+1,0:ny+1)
      real, intent(in) :: ti(0:nx+1,0:ny+1)
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: pri(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: zeff(0:nx+1,0:ny+1)
      real, intent(in) :: gtex(0:nx+1,0:ny+1)
      real, intent(in) :: gtix(0:nx+1,0:ny+1)
      real, intent(in) :: gpex(0:nx+1,0:ny+1)
      real, intent(in) :: gpix(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ex(0:nx+1,0:ny+1)
      real, intent(in) :: loglambda(0:nx+1,0:ny+1)
      real, intent(in) :: netap(0:nx+1,0:ny+1)
      real, intent(in) :: fqp(0:nx+1,0:ny+1)
      real, intent(inout) :: frice(0:nx+1,0:ny+1)
      real, intent(inout) :: frici(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: upe(0:nx+1,0:ny+1)
      real, intent(inout) :: upi(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: uup(0:nx+1,0:ny+1,1:nisp)
      integer ix2

      ix2 = ixp1(ix,iy)
      call up_cf_mombalni(ix, ix2, iy, ne, te, ti, ni, up, pri, zeff,
     .     gtex, gtix, gpex, gpix, ex, loglambda, netap, fqp, frice,
     .     frici, upe, upi)
      call up_cf_upi(ix, iy, cutlo3, up, upi, uup)
      return
      END SUBROUTINE bc_up_pl_fric


      SUBROUTINE up_cf_uu(ixs, ixe, iys, iye, ixx, ifld, uup, v2, vytan,
     .     ni, v2ce, v2cd, uu, uz)
c     The ion face velocities of species ifld: uu, the parallel flow's
c     poloidal projection uup plus the cross-field drifts and the
c     poloidal density-gradient diffusion (difax), and the toroidal uz.
c     ixx > 0: per row first the face left of ixx, (ixm1(ixx,iy), ixx),
c     with b02d's sign at ixx (the initial ix of the window, i1); ixl
c     is the face's left cell, ixx its right one
c REACH uu <- uup x 0:0 y 0:0 ; v2 x 0:0 y 0:0 ; vytan x 0:0 y 0:0 ; ni x 0:+1 y 0:0
c REACH uz <- uup x 0:0 y 0:0 ; v2ce x 0:0 y 0:0 ; v2cd x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp
      use Selec, only: ixm1, ixp1
      use Comgeo, only: gxf, rrv
      use Bfield, only: rbfbt, b02d
      use Comtra, only: difax
      use Coefeq, only: cftef, cftdd
      integer, intent(in) :: ixs, ixe, iys, iye, ixx, ifld
      real, intent(in) :: uup(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: v2(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: vytan(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: v2ce(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: v2cd(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: uu(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: uz(0:nx+1,0:ny+1,1:nisp)
      integer iy, ix, ix2, ixl
         do iy = iys, iye
            if (ixx .gt. 0) then  # il is initial ix; here for uu(ixm1(i1-1,,)
               ixl = ixm1(ixx,iy)
               uu(ixl,iy,ifld) = uup(ixl,iy,ifld) +
     .                           0.5 * (rbfbt(ixx,iy) + rbfbt(ixl,iy)) *
     .                           v2(ixl,iy,ifld) - vytan(ixl,iy,ifld) -
     .                         difax(ifld) * 0.5 * ( ( 0.5*(
     .                         ni(ixl,iy,ifld)/ni(ixx,iy,ifld) +
     .                         ni(ixx,iy,ifld)/ni(ixl,iy,ifld)) -1)**2 ) *
     .                        (ni(ixx,iy,ifld)-ni(ixl,iy,ifld))*gxf(ixl,iy)
     .                       /(ni(ixx,iy,ifld)+ni(ixl,iy,ifld))
               uz(ixl,iy,ifld) = -uup(ixl,iy,ifld)/rrv(ixl,iy)*
     .          0.5*(rbfbt(ixx,iy) + rbfbt(ixl,iy)) + sign(1.,b02d(ixx,iy))*
     .               (cftef*v2ce(ixl,iy,ifld)+cftdd*v2cd(ixl,iy,ifld))*
     .                                                       rrv(ixl,iy)
            endif
            do ix = ixs, ixe    #now the remainder of the uu(ix,,)
               ix2 = ixp1(ix,iy)
               uu(ix,iy,ifld) = uup(ix,iy,ifld) +
     .                          0.5 * (rbfbt(ix,iy) + rbfbt(ix2,iy)) *
     .                          v2(ix,iy,ifld) - vytan(ix,iy,ifld) -
     .                         difax(ifld) * 0.5 * ( ( 0.5*(
     .                         ni(ix,iy,ifld)/ni(ix2,iy,ifld) +
     .                         ni(ix2,iy,ifld)/ni(ix,iy,ifld)) -1)**2 ) *
     .                        (ni(ix2,iy,ifld)-ni(ix,iy,ifld))*gxf(ix,iy)
     .                       /(ni(ix2,iy,ifld)+ni(ix,iy,ifld))
               uz(ix,iy,ifld) = -uup(ix,iy,ifld)/rrv(ix,iy)*
     .          0.5*(rbfbt(ix,iy) + rbfbt(ix2,iy)) + sign(1.,b02d(ix,iy))*
     .               (cftef*v2ce(ix,iy,ifld)+cftdd*v2cd(ix,iy,ifld))*
     .                                                       rrv(ix,iy)
            enddo
         enddo
      return
      END SUBROUTINE up_cf_uu


      SUBROUTINE up_cf_impbohm(iys, iye, te, ti, v2ce, vytan, uu, upi)
c     The species without a full momentum equation (ifld > nusp, nhsp+1 ..
c     nfsp): uu and upi at the plates from the generalized Bohm condition
c     (isimpon > 0), left plate with isfixlb = 0, right plate with isfixrb
c     = 0 (face nx of a closed core row keeps its own; the guard face
c     ixrb+1 copies face ixrb). cs and ueb are locals (were the UEpar
c     scratch cs and a local of calc_friction). Not declared: the guard
c     copies uu(ixrb+1) = uu(ixrb), upi(ixrb+1) = upi(ixrb), a read at
c     x -1 of the value this kernel (or, on a closed core row, up_cf_uu
c     and up_cf_upi) wrote at ixrb: a self-read reach.py cannot compose,
c     into the guard face, which no interior residual reads (declared as
c     uu <- te x -1:0 it made the window read SHORT in xrinc through
c     resco <- te x -2, a guard row bouncon overwrites; T482 M2 review)
c REACH uu <- te x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; v2ce x 0:0 y 0:0 ; vytan x 0:0 y 0:0
c REACH upi <- te x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; v2ce x 0:0 y 0:0 ; vytan x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, nxpt, nhsp, nusp, nfsp
      use Xpoint_indices, only: ixlb, ixrb
      use Bcond, only: isfixlb, isfixrb, cfueb
      use UEpar, only: csfacrb, csfacti
      use Coefeq, only: cf2ef
      use Compla, only: mi
      use Comgeo, only: rrv
      use Bfield, only: rbfbt
      integer, intent(in) :: iys, iye
      real, intent(in) :: te(0:nx+1,0:ny+1)
      real, intent(in) :: ti(0:nx+1,0:ny+1)
      real, intent(in) :: v2ce(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: vytan(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: uu(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: upi(0:nx+1,0:ny+1,1:nisp)
      integer iy, jx, ifld, ixt0, ixt, ixt1
      real cs, ueb
      logical closed_face
        do jx = 1, nxpt
	  ixt0 = ixlb(jx)
          ixt = ixrb(jx)+1
          ixt1 = ixrb(jx)
	  do ifld = nhsp+1, nfsp
            if(ifld > nusp) then  #species without full mom eqn
	      do iy = iys, iye
c ..          first left plate(s)
                if(isfixlb(jx) == 0) then # set upi for left plate
                  cs = csfacrb(ifld,jx)*sqrt( (te(ixt0,iy) +
     .                            csfacti*ti(ixt0,iy))/mi(ifld) )
                  ueb = cfueb*( cf2ef*v2ce(ixt0,iy,ifld)*rbfbt(ixt0,iy) -
     .                            vytan(ixt0,iy,ifld) )/rrv(ixt0,iy)
	          uu(ixt0,iy,ifld) = -rrv(ixt0,iy)*cs
                  upi(ixt0,iy,ifld) = -(cs - ueb)
                endif
c ..          switch to right plate(s)
                if(isfixrb(jx) == 0) then
                  cs = csfacrb(ifld,jx)*sqrt( (te(ixt1,iy) +
     .                            csfacti*ti(ixt1,iy))/mi(ifld) )
                  ueb = cfueb*( cf2ef*v2ce(ixt1,iy,ifld)*rbfbt(ixt,iy) -
     .                            vytan(ixt1,iy,ifld) )/rrv(ixt1,iy)
c ...             face nx of a closed core row keeps its own uu, upi; the guard copies stay (T413 S16)
                  if (.not. closed_face(ixt1,iy)) then
	            uu(ixt1,iy,ifld) = rrv(ixt1,iy)*cs
                    upi(ixt1,iy,ifld) = cs - ueb
                  endif
	          uu(ixt,iy,ifld) = uu(ixt1,iy,ifld)
                  upi(ixt,iy,ifld) = upi(ixt1,iy,ifld)
                endif
              enddo
            endif   #checks if ifld > nusp
          enddo
        enddo
      return
      END SUBROUTINE up_cf_impbohm


c-----------------------------------------------------------------------
      subroutine mombal0 (nisp, nhsp, nzsp, minu, ziin,
     .                                      misotope, natomic, nchstate)
c ... Compute 'misotope', 'nchstate', and 'natomic', and allocate memory
c     for arrays used in subroutine mombal.
 
      implicit none

c ... Input arguments:
      integer nisp      # total number of ion species
      integer nhsp      # total number of hydrogenic ion species
      integer nzsp(ngspmx-1)   # number of charge states for each imp isotope
      real minu(nisp)   # mass (in amu) of ion species
      real ziin(nisp)   # charge (in units of e) of ion species

c ... Output arguments:
      integer misotope  # total number of isotopes (including electrons)
      integer natomic(*)   # maximum charge state of each isotope
      integer nchstate     # maximum charge state among all isotopes

c ... Local variables:
      integer misa, ifld, jz
	  
c ... Loop over ion species, looking for change to a new isotope, and
c     finding maximum charge state.
      natomic(1) = 1   # electrons are "isotope 1"
      nchstate = 0
      misa = 2
      do ifld = 1, nhsp
         natomic(misa) = max(nint(ziin(ifld)), 1)   # must be .ge. 1
         nchstate = max(nchstate, natomic(misa)) 
         if (ifld .eq. nhsp) go to 50
         if (minu(ifld+1) .ne. minu(ifld)) misa = misa + 1
      enddo
 50   misotope = misa
      do jz = 1, ngspmx-1
         if (nzsp(jz)==0) break
         misotope = misotope + 1
	 if (misotope .gt. MXMISO) then
           call remark("subroutine mombal0 error: ")
           call remark("To avoid write out-of-bounds for array natomic")
           call remark("increase the value of MXMISO and recompile.")
               call xerrab('Error in subroutine mombal0: to avoid write out-of-bounds for array natomic, increase the value of '//
     .            'MXMISO and recompile')
         endif
         natomic(misotope) = nzsp(jz)
         nchstate = max(nchstate, natomic(misotope)) 
      enddo

c ... Allocate memory for arrays used in subroutine mombal.
      call gallot("Reduced_ion_interface", 0)

      return
      end
c****** end of subroutine mombal0 ************
c-----------------------------------------------------------------------
      subroutine up_cf_mombal (ix, ix1, iy, ne, te, ti, ni, ng, up,
     .     pri, gtex, gtix, gpex, gpix, ex, loglambda, fqp, frice,
     .     frici, upe, upi, upifmb)
c ... Prepare information needed to call Steve Hirshman reduced-ion
c     momentum-balance routine, and distribute results from it.
c     Note that results are computed at a poloidal density-cell face.
c     The parallel flow velocities are returned in arrays up and upe.
c     (T482 M2: the face kernel of mombal, the pandf arrays as arguments)
c REACH frice <- ne x 0:+1 y 0:0 ; te x 0:+1 y 0:0 ; ti x 0:+1 y 0:0 ; ni x 0:+1 y 0:0 ; ng x 0:+1 y 0:0 ; up x 0:0 y 0:0 ; pri x 0:+1 y 0:0 ; gtex x 0:0 y 0:0 ; gtix x 0:0 y 0:0 ; gpex x 0:0 y 0:0 ; gpix x 0:0 y 0:0 ; ex x 0:0 y 0:0 ; loglambda x 0:0 y 0:0
c REACH frici <- ne x 0:+1 y 0:0 ; te x 0:+1 y 0:0 ; ti x 0:+1 y 0:0 ; ni x 0:+1 y 0:0 ; ng x 0:+1 y 0:0 ; up x 0:0 y 0:0 ; pri x 0:+1 y 0:0 ; gtex x 0:0 y 0:0 ; gtix x 0:0 y 0:0 ; gpex x 0:0 y 0:0 ; gpix x 0:0 y 0:0 ; ex x 0:0 y 0:0 ; loglambda x 0:0 y 0:0
c REACH upe <- ne x 0:+1 y 0:0 ; te x 0:+1 y 0:0 ; ti x 0:+1 y 0:0 ; ni x 0:+1 y 0:0 ; ng x 0:+1 y 0:0 ; up x 0:0 y 0:0 ; pri x 0:+1 y 0:0 ; gtex x 0:0 y 0:0 ; gtix x 0:0 y 0:0 ; gpex x 0:0 y 0:0 ; gpix x 0:0 y 0:0 ; ex x 0:0 y 0:0 ; loglambda x 0:0 y 0:0
c REACH upi <- ne x 0:+1 y 0:0 ; te x 0:+1 y 0:0 ; ti x 0:+1 y 0:0 ; ni x 0:+1 y 0:0 ; ng x 0:+1 y 0:0 ; up x 0:0 y 0:0 ; pri x 0:+1 y 0:0 ; gtex x 0:0 y 0:0 ; gtix x 0:0 y 0:0 ; gpex x 0:0 y 0:0 ; gpix x 0:0 y 0:0 ; ex x 0:0 y 0:0 ; loglambda x 0:0 y 0:0
c REACH upifmb <- ne x 0:+1 y 0:0 ; te x 0:+1 y 0:0 ; ti x 0:+1 y 0:0 ; ni x 0:+1 y 0:0 ; ng x 0:+1 y 0:0 ; up x 0:0 y 0:0 ; pri x 0:+1 y 0:0 ; gtex x 0:0 y 0:0 ; gtix x 0:0 y 0:0 ; gpex x 0:0 y 0:0 ; gpix x 0:0 y 0:0 ; ex x 0:0 y 0:0 ; loglambda x 0:0 y 0:0
c REACH fqp <- ne x 0:+1 y 0:0 ; te x 0:+1 y 0:0 ; ti x 0:+1 y 0:0 ; ni x 0:+1 y 0:0 ; ng x 0:+1 y 0:0 ; up x 0:0 y 0:0 ; pri x 0:+1 y 0:0 ; gtex x 0:0 y 0:0 ; gtix x 0:0 y 0:0 ; gpex x 0:0 y 0:0 ; gpix x 0:0 y 0:0 ; ex x 0:0 y 0:0 ; loglambda x 0:0 y 0:0

      implicit none

c ... Input arguments:
      integer ix    # poloidal index of density cell to left of face
      integer ix1   # poloidal index of density cell to right of face
      integer iy    # radial index of density cell

c ... Static inputs and the reduced-ion scratch (Reduced_ion_interface):
      use Dim, only: nx, ny, nisp, nusp, ngsp
      use Comgeo, only: sx, rrv
      use Compla, only: zi, mi, znucl
      use Comflo, only: cfparcur
      use UEint, only: minu, ziin
      use Reduced_ion_interface, only: misotope, nchstate, natomic
      use Reduced_ion_interface, only: amu, tempa, qneut, uneut, den
      use Reduced_ion_interface, only: gradp, gradt, friction, nuion
      use Reduced_ion_interface, only: nurec, qcond, ucond, friccomp
      use Imprad, only: ismctab, isupimpap
      use Phyvar, only: ev
      use Comtra, only: fricflf, sigvi_floor
      use Share, only: cutlo
      real, intent(in) :: ne(0:nx+1,0:ny+1)
      real, intent(in) :: te(0:nx+1,0:ny+1)
      real, intent(in) :: ti(0:nx+1,0:ny+1)
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: pri(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: gtex(0:nx+1,0:ny+1)
      real, intent(in) :: gtix(0:nx+1,0:ny+1)
      real, intent(in) :: gpex(0:nx+1,0:ny+1)
      real, intent(in) :: gpix(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ex(0:nx+1,0:ny+1)
      real, intent(in) :: loglambda(0:nx+1,0:ny+1)
      real, intent(inout) :: fqp(0:nx+1,0:ny+1)
      real, intent(inout) :: frice(0:nx+1,0:ny+1)
      real, intent(inout) :: frici(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: upe(0:nx+1,0:ny+1)
      real, intent(inout) :: upi(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: upifmb(0:nx+1,0:ny+1,1:nisp)

c ... External functions:
      real rra, rsa

c ... Local variables:
      integer ifld, misa, nz
      integer ldir
      real rdum, dloglam, epar, parcurrent, umass, lmfpe, lmfpi,
     .     ltmax, tif, flxlimf, umassni, massni

c ... Determine a flux-limit factor for all input terms by finding the min
c ... scale length. First consider the electrons
      den(1,1) = 0.5 * (ne(ix,iy) + ne(ix1,iy))
      tempa(1) = 0.5 * (te(ix,iy) + te(ix1,iy))
      tif = 0.5 * (ti(ix,iy) + ti(ix1,iy))
      ltmax = min( abs(tempa(1)/(rrv(ix,iy)*gtex(ix,iy) + cutlo)),
     .             abs(tif/(rrv(ix,iy)*gtix(ix,iy) + cutlo)),
     .             abs(den(1,1)*tempa(1)/
     .                          (rrv(ix,iy)*gpex(ix,iy) + cutlo)) )
      lmfpe = 1.e16*((tempa(1)/ev)**2/den(1,1)) #Approx Coulomb e-mean-free-path
      lmfpi = 1.e16*(tif/ev)**2/den(1,1)  # Approx. Coulomb i-mean-free-path
c ... Now check ion pressure gradient scale-lengths
      do nz = 1, 1   # previously nisp - only do majority species now
         if (zi(nz) .gt. 1.e-10) then  # omits neutrals species
            ltmax = min( ltmax, abs( 0.5*(pri(ix,iy,nz)+pri(ix1,iy,nz))/
     .                           (rrv(ix,iy)*gpix(ix,iy,nz) + cutlo) ) )
         endif
      enddo
      flxlimf = 1 / (1 + fricflf*((lmfpe+lmfpi)/ltmax)**2)

c ... Store electron density and temperature, gradients of electron
c     pressure and temperature, (hydrogenic) gas density, ionization rate
c     of gas, and a few other (physically meaningless) quantities for which
c     there are array locations.
      amu(1) = 5.45e-4
      gradp(1,1) = flxlimf*rrv(ix,iy) * gpex(ix,iy)
      gradt(1,1) = flxlimf*rrv(ix,iy) * gtex(ix,iy)
      den(2,0) = 0.5 * (ng(ix,iy,1) + ng(ix1,iy,1))
      nuion(2,0) = den(1,1) * (rsa(tempa(1), den(1,1), 0., 0)
     .                         + sigvi_floor)
      den(1,0) = 0.
      qneut(1) = 0.
      uneut(1) = up(ix,iy,1)  # netural velocity. Cant be zero?; was umass
      nuion(1,0) = 0.
      nuion(1,1) = 0.
      nurec(1,1) = 0.

c ... Loop over isotopes.
      ifld = 1
      do misa = 2, misotope
         amu(misa) = minu(ifld)   # Store mass of this isotope

c ... Store ionization rate of neutral if this isotope is an impurity.
         if (natomic(misa) .gt. 1) then
            den(misa,0) = 0.              # impurity neutral density
            if (ismctab .eq. 1) then
               call imprates(tempa(1), 0, natomic(misa),
     .                       nuion(misa,0), rdum, rdum) 
               nuion(misa,0) = den(1,1)*nuion(misa,0) #sigv-->ne*sigv
            elseif (ismctab .eq. 2) then
               call mcrates(den(1,1), tempa(1), 0., 0, natomic(misa),
     .                      znucl(ifld), nuion(misa,0), rdum, rdum)
               nuion(misa,0) = den(1,1)*nuion(misa,0) #sigv-->ne*sigv
            endif
         endif

c ...    Loop over charged states, storing ni and parallel gradients
c        of pressure and Ti at poloidal density-cell faces.
         do nz = 1, natomic(misa)
            den(misa,nz) = 0.5 * (ni(ix,iy,ifld) + ni(ix1,iy,ifld))
            gradp(misa,nz) = flxlimf*rrv(ix,iy) * gpix(ix,iy,ifld)
            tempa(misa) = 0.5 * (ti(ix,iy) + ti(ix1,iy))
            gradt(misa,nz) = flxlimf*rrv(ix,iy) * gtix(ix,iy) 
c .......   Get ionization and recombination rates.
c           Note that nuion has no meaning for the fully-stripped state,
c           but space is available to store zero returned by imprates.
            if (isupimpap .eq. 0) then  # omit atomic physics coupling in up
               nuion(misa,nz) = 0.
               nurec(misa,nz) = 0.
            elseif (natomic(misa) .eq. 1) then   # hydrogenic isotope
               nuion(misa,1) = 0.
               nurec(misa,1) = den(1,1) *
     .                         rra(tempa(1), den(1,1), 0., 1)
            else                             # impurity isotope
               if (ismctab .eq. 1) then
                  call imprates(tempa(1), nz, natomic(misa),
     .                          nuion(misa,nz), nurec(misa,nz), rdum)
                  nuion(misa,nz) = den(1,1)*nuion(misa,nz) #sigv-->ne*sigv
                  nurec(misa,nz) = den(1,1)*nurec(misa,nz)
               elseif (ismctab .eq. 2) then
                  call mcrates(den(1,1), tempa(1), 0., nz, natomic(misa),
     .                znucl(ifld), nuion(misa,nz), nurec(misa,nz), rdum)
                  nuion(misa,nz) = den(1,1)*nuion(misa,nz) #sigv-->ne*sigv
                  nurec(misa,nz) = den(1,1)*nurec(misa,nz)
               endif
            endif
            ifld = ifld + 1
c ...       Skip the inertial-neutral slot after a hydrogenic isotope by
c           its charge, as at label 60 and in mombalni (T177; was
c           isupgon(ifld-1), a gas index read with an ion slot, out of
c           bounds past ngspmx with carbon). Nested ifs: ziin(ifld) is
c           read only for ifld <= nisp.
            if (natomic(misa) .eq. 1) then
               if (ifld .le. nisp) then
                  if (ziin(ifld) .lt. 1.e-10) ifld = ifld + 1
               endif
            endif
         enddo    # end of loop over charge states with index nz
      enddo    # end of loop over isotopes with index misa

c ... Set up other inputs for fmombal, including flow velocities.
 50   epar = flxlimf*rrv(ix,iy) * ex(ix,iy)
      umassni = 0.
      massni = 0.
      do ifld = 1, nusp
        if(zi(ifld) .gt. 1.e-20) then
          umassni = umassni + mi(ifld)*ni(ix,iy,ifld)*up(ix,iy,ifld)
          massni = massni + mi(ifld)*ni(ix,iy,ifld)
        endif
      enddo
      umass = umassni/massni
      do misa = 2, misotope
         qneut(misa) = 0.
         uneut(misa) = up(ix,iy,1)  # use hydr ion as default (orig)
      enddo
      ldir = 2
      dloglam = loglambda(ix,iy)

c ... Call Steve Hirshman reduced-ion momentum-balance routine.
      call fmombal(amu,den,dloglam,epar,friction,gradp,gradt,
     >	 nuion,nurec,qcond,qneut,ucond,uneut,umass,
     >   parcurrent,tempa,natomic,misotope,nchstate,ldir,friccomp)

c ... Distribute results into arrays used in pandf.  Note that we do
c     nothing with qcond.
      fqp(ix,iy) = cfparcur*parcurrent * rrv(ix,iy)*sx(ix,iy)
      frice(ix,iy) = friction(1,1)
      upe(ix,iy) = ucond(1,1)
      ifld = 0
      do misa = 2, misotope
         do nz = 1, natomic(misa)
 60         ifld = ifld + 1
            if (ziin(ifld) .lt. 1.e-10) goto 60    #omits neutral species
            frici(ix,iy,ifld) = friction(misa,nz)
            upi(ix,iy,ifld) = ucond(misa,nz)
            upifmb(ix,iy,ifld) = ucond(misa,nz)    #diagnostic only
         enddo
      enddo

      return
      end subroutine up_cf_mombal

      subroutine mombal (ix,ix1,iy)
c ... Python-callable (bbb.v): up_cf_mombal at the face (ix, ix1, iy)
c     with the pandf arrays (T482 M2)
      implicit none
      integer ix, ix1, iy
      Use(Compla)       # ne,te,ti,ni,ng,up,pri,loglambda,upe,upi,upifmb
      Use(Gradients)    # gtex,gtix,gpex,gpix,ex
      Use(Comflo)       # fqp
      Use(Cfric)        # frice,frici
      call up_cf_mombal(ix, ix1, iy, ne, te, ti, ni, ng, up, pri, gtex,
     .     gtix, gpex, gpix, ex, loglambda, fqp, frice, frici, upe, upi,
     .     upifmb)
      return
      end
c****** end of subroutine mombal ************
c-----------------------------------------------------------------------
      subroutine up_cf_mombalni (ix, ix1, iy, ne, te, ti, ni, up, pri,
     .     zeff, gtex, gtix, gpex, gpix, ex, loglambda, netap, fqp,
     .     frice, frici, upe, upi)
c ... Use force balance for the impurity momentum equation, neglecting
c     inertia, viscosity, and atomic-physics coupling ala Knoll, Campbell.
c     We also use Keilhacker, et al., Nucl. Fusion., Vol. 31, 537 (1991)
c     which differs somewhat from Campbell: alfi gets divided by zeffv
c     but we retain the extra term 0.6*... in betai from Campbell.
c     Note that results are computed at a poloidal density-cell face.
c     The parallel flow velocities are returned in arrays up and upe.
c     (T482 M2: the face kernel of mombalni, the pandf arrays as
c     arguments; betai, alfe and the reduced-ion scratch keep the values
c     of the last face, as before)
c REACH frice <- ne x 0:+1 y 0:0 ; te x 0:+1 y 0:0 ; ti x 0:+1 y 0:0 ; ni x 0:+1 y 0:0 ; up x 0:0 y 0:0 ; pri x 0:+1 y 0:0 ; zeff x 0:+1 y 0:0 ; gtex x 0:0 y 0:0 ; gtix x 0:0 y 0:0 ; gpex x 0:0 y 0:0 ; gpix x 0:0 y 0:0 ; ex x 0:0 y 0:0 ; loglambda x 0:0 y 0:0 ; netap x 0:0 y 0:0 ; fqp x 0:0 y 0:0
c REACH frici <- ne x 0:+1 y 0:0 ; te x 0:+1 y 0:0 ; ti x 0:+1 y 0:0 ; ni x 0:+1 y 0:0 ; up x 0:0 y 0:0 ; pri x 0:+1 y 0:0 ; zeff x 0:+1 y 0:0 ; gtex x 0:0 y 0:0 ; gtix x 0:0 y 0:0 ; gpex x 0:0 y 0:0 ; gpix x 0:0 y 0:0 ; ex x 0:0 y 0:0 ; loglambda x 0:0 y 0:0 ; netap x 0:0 y 0:0 ; fqp x 0:0 y 0:0
c REACH upe <- ne x 0:+1 y 0:0 ; te x 0:+1 y 0:0 ; ti x 0:+1 y 0:0 ; ni x 0:+1 y 0:0 ; up x 0:0 y 0:0 ; pri x 0:+1 y 0:0 ; zeff x 0:+1 y 0:0 ; gtex x 0:0 y 0:0 ; gtix x 0:0 y 0:0 ; gpex x 0:0 y 0:0 ; gpix x 0:0 y 0:0 ; ex x 0:0 y 0:0 ; loglambda x 0:0 y 0:0 ; netap x 0:0 y 0:0 ; fqp x 0:0 y 0:0
c REACH upi <- ne x 0:+1 y 0:0 ; te x 0:+1 y 0:0 ; ti x 0:+1 y 0:0 ; ni x 0:+1 y 0:0 ; up x 0:0 y 0:0 ; pri x 0:+1 y 0:0 ; zeff x 0:+1 y 0:0 ; gtex x 0:0 y 0:0 ; gtix x 0:0 y 0:0 ; gpex x 0:0 y 0:0 ; gpix x 0:0 y 0:0 ; ex x 0:0 y 0:0 ; loglambda x 0:0 y 0:0 ; netap x 0:0 y 0:0 ; fqp x 0:0 y 0:0

      implicit none

c ... Input arguments:
      integer ix    # poloidal index of density cell to left of face
      integer ix1   # poloidal index of density cell to right of face
      integer iy    # radial index of density cell

c ... Static inputs, betai and alfe, and the reduced-ion scratch:
      use Dim, only: nx, ny, nisp, nhsp, nusp
      use Comgeo, only: sx, rrv, vol
      use UEpar, only: isupgon, isofric, is_z0_imp_const
      use UEpar, only: z0_imp_const
      use Cfric, only: cfgte, cfgti, cftaud, alfe, betai
      use Cfric, only: isbetaicalc, isalfecalc
      use Compla, only: zi, mi
      use UEint, only: ziin
      use Reduced_ion_interface, only: misotope, natomic, dztot
      use Reduced_ion_interface, only: tempa, den, gradp, gradt
      use Phyvar, only: ev, qe
      use Comtra, only: fricflf, fupe_cur
      use Share, only: cutlo
      use Coefeq, only: cfnetap
      use Volsrc, only: volmsor
      use Conduc, only: pondomfpari_use
      real, intent(in) :: ne(0:nx+1,0:ny+1)
      real, intent(in) :: te(0:nx+1,0:ny+1)
      real, intent(in) :: ti(0:nx+1,0:ny+1)
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: pri(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: zeff(0:nx+1,0:ny+1)
      real, intent(in) :: gtex(0:nx+1,0:ny+1)
      real, intent(in) :: gtix(0:nx+1,0:ny+1)
      real, intent(in) :: gpex(0:nx+1,0:ny+1)
      real, intent(in) :: gpix(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ex(0:nx+1,0:ny+1)
      real, intent(in) :: loglambda(0:nx+1,0:ny+1)
      real, intent(in) :: netap(0:nx+1,0:ny+1)
      real, intent(in) :: fqp(0:nx+1,0:ny+1)
      real, intent(inout) :: frice(0:nx+1,0:ny+1)
      real, intent(inout) :: frici(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: upe(0:nx+1,0:ny+1)
      real, intent(inout) :: upi(0:nx+1,0:ny+1,1:nisp)


c ... Local variables:
      integer ifld, misa, nz
      integer ldir
      real rdum, tdum, dloglam, epar, parcurrent, umass, lmfpe, lmfpi,
     .     zeffv, z0, taud, taudeff, ltmax, tif, flxlimf,
     .     dzj, dzz2tot


c ... Determine a flux-limit factor for all input terms by finding the min
c ... scale length. First consider the electrons
      den(1,1) = 0.5 * (ne(ix,iy) + ne(ix1,iy))
      tempa(1) = 0.5 * (te(ix,iy) + te(ix1,iy))
      tif = 0.5 * (ti(ix,iy) + ti(ix1,iy))
      ltmax = min( abs(tempa(1)/(rrv(ix,iy)*gtex(ix,iy) + cutlo)),
     .             abs(tif/(rrv(ix,iy)*gtix(ix,iy) + cutlo)),
     .             abs(den(1,1)*tempa(1)/
     .                          (rrv(ix,iy)*gpex(ix,iy) + cutlo)) )
      lmfpe = 1.e16*((tempa(1)/ev)**2/den(1,1)) #Approx Coulomb e-mean-free-path
      lmfpi = 1.e16*((tif/ev)**2/den(1,1))  # Approx. Coulomb i-mean-free-path
c ... Now check ion pressure gradient scale-lengths
      do nz = 1, 1      # previously nisp - only do majority species now
         if (zi(nz) .gt. 1.e-10) then  # omits neutrals species
            ltmax = min( ltmax, abs( 0.5*(pri(ix,iy,nz)+pri(ix1,iy,nz))/
     .                           (rrv(ix,iy)*gpix(ix,iy,nz) + cutlo) ) )
         endif
      enddo
      flxlimf = 1 / (1 + fricflf*((lmfpe+lmfpi)/ltmax)**2)

c ... Store electron density and temperature, gradients of electron
c     pressure and temperature, (hydrogenic) gas density, ionization rate
c     of gas, and a few other (physically meaningless) quantities for which
c     there are array locations.
      gradp(1,1) = rrv(ix,iy) * gpex(ix,iy)
      gradt(1,1) = rrv(ix,iy) * gtex(ix,iy)
      frice(ix,iy) = -0.71*flxlimf*den(1,1)*gradt(1,1) +
     .                cfnetap*qe*netap(ix,iy)*fqp(ix,iy)/sx(ix,iy)

c ... Loop over charge states to get total impurity density
      ifld = nhsp
      dztot = 0.
      dzz2tot = 0.
      do misa = 3, misotope
         do nz = 1, natomic(misa)
            ifld = ifld + 1
            dzj = 0.5 * (ni(ix,iy,ifld) + ni(ix1,iy,ifld))
            dztot = dztot + dzj
            dzz2tot = dzz2tot + dzj*zi(ifld)**2
         enddo
      enddo

c ... Set the hydrogen values based on electrons (trace limit)
ccc      frici(ix,iy,1) = - frice(ix,iy)   # needed for hydrogen
ccc   For arbitrary impurity concentration use the following frici:
      frici(ix,iy,1) = - frice(ix,iy) *
     .                   ni(ix,iy,1)*zi(1)**2/(ne(ix,iy)*zeff(ix,iy))
      upe(ix,iy) = up(ix,iy,1) - fupe_cur*fqp(ix,iy)/( sx(ix,iy)*qe*
     .                         rrv(ix,iy)*0.5*(ne(ix,iy)+ne(ix1,iy)) )
      upi(ix,iy,1) = up(ix,iy,1)
      den(2,1) = 0.5 * (ni(ix,iy,1) + ni(ix1,iy,1))
           
c ... Loop over isotopes for friction coefficients
      ifld = 1
      do misa = 3, misotope      # only executed if impurities are present

c ... Loop over charged states, storing ni and parallel gradients
c ... of pressure and Ti at poloidal density-cell faces.
         do nz = 1, natomic(misa)  # note: hydrogen friction set above
            ifld = ifld + 1
            if (ziin(ifld) .lt. 1.e-10) ifld = ifld+1 #skip gas index
            den(misa,nz) = 0.5 * (ni(ix,iy,ifld) + ni(ix1,iy,ifld))
            gradp(misa,nz) = rrv(ix,iy) * gpix(ix,iy,ifld) -
     .                                      pondomfpari_use(ix,iy,ifld)
            tempa(misa) = 0.5 * (ti(ix,iy) + ti(ix1,iy))
            gradt(misa,nz) = rrv(ix,iy) * gtix(ix,iy) 
            zeffv = 0.5*(zeff(ix,iy)+zeff(ix1,iy))
            if (is_z0_imp_const == 0) then
              z0 = den(1,1)*zeffv/den(2,1) - 1.
            else # fixed user input
              z0 = z0_imp_const
            endif
            if (isbetaicalc(ifld) == 1) then
              betai(ifld)=cfgti*1.56*zi(ifld)**2*(1+1.414*z0)*(1+.52*z0)/
     .                       ( (1+2.65*z0)*(1+.285*z0)*( z0 + 
     .                         sqrt( 0.5*(mi(1)+mi(ifld))/mi(ifld)) ) )
     .                       + 0.6*(zi(ifld)**2*den(misa,nz)/dzz2tot - 1.)
            endif
            if (isalfecalc(ifld) == 1) then
              alfe(ifld) = cfgte*2.2*zi(ifld)**2*(1+.52*zeffv) /
     .                      ( (1+2.65*zeffv)*(1+.285*zeffv)*zeffv )
            endif
c... NOTE:next coefficient 12*pi*sqrt(pi/2)*epsilon**2/e**4 = 5.624e54 in mks
            taud =cftaud*5.624e54*sqrt(mi(1))*mi(ifld)*tempa(misa)**1.5 /
     .             ( loglambda(ix,iy)*den(misa,nz)*zi(ifld)**2*
     .                                                 (mi(1)+mi(ifld)) )
            taudeff = flxlimf*taud*den(misa,nz)*(1+2.65*z0)*(1+.285*z0) /
     .                         ( den(1,1)*(1+.24*z0)*(1+.93*z0) )
            upi(ix,iy,ifld) = up(ix,iy,1) + (taudeff/mi(1)) * (
     .                         - gradp(misa,nz)/den(misa,nz)
     .                         + alfe(ifld)*gradt(1,1) 
     .                         + betai(ifld)*gradt(misa,nz) 
     .                         + qe*zi(ifld)*rrv(ix,iy)*ex(ix,iy) 
     .                         + volmsor(ix,iy,ifld)/
     .                                       (den(misa,nz)*vol(ix,iy)) )
c ...       For force balance, frici just balances E-field and pressure
c ...       No flxlimf for 1st option; it only enhances (1/taudeff)
            if (nusp-isupgon(1) .eq. 1) then  #only frici(,,1) used here
              frici(ix,iy,ifld) =-qe*zi(ifld)*den(misa,nz)*
     .                           rrv(ix,iy)*ex(ix,iy) + gradp(misa,nz)  
            else # multi ion mom eqns; drag calc elsewhere (w0) if isofric=1
              frici(ix,iy,ifld) =flxlimf*den(misa,nz)*( 
     .                                          alfe(ifld)*gradt(1,1) + 
     .                                     betai(ifld)*gradt(misa,nz) + 
     .                                               (1-isofric)*mi(1)*
     .                           (up(ix,iy,1)-up(ix,iy,ifld))/ taudeff )
            endif
         enddo
      enddo

      return
      end subroutine up_cf_mombalni

      subroutine mombalni (ix,ix1,iy)
c ... Python-callable (bbb.v): up_cf_mombalni at the face (ix, ix1, iy)
c     with the pandf arrays (T482 M2)
      implicit none
      integer ix, ix1, iy
      Use(Compla)       # ne,te,ti,ni,up,pri,zeff,loglambda,netap,upe,upi
      Use(Gradients)    # gtex,gtix,gpex,gpix,ex
      Use(Comflo)       # fqp
      Use(Cfric)        # frice,frici
      call up_cf_mombalni(ix, ix1, iy, ne, te, ti, ni, up, pri, zeff,
     .     gtex, gtix, gpex, gpix, ex, loglambda, netap, fqp, frice,
     .     frici, upe, upi)
      return
      end
c****** end of subroutine mombalni ************

      SUBROUTINE calc_plasma_diffusivities
c     Stage 5: the anomalous diffusivities (co_diff, T482 M1). fcdifu as
c     pandf uses it, then per species the Bohm coefficients (isbohmcalc
c     > 0 with a facb* on; isbohmcalc = 2 averages them with the
c     constant ones), the (B0/B) profiles of isbohmcalc = 3, and the
c     betap-dependent diffusion of isdifbetap = 1, in today's order
c STAGE 5 OUT kybohm,kxbohm,dif_use,difp_use,dif2_use,tray_use,trax_use,kye_use,kyi_use,kxe_use,kxi_use,dutm_use,vy_use,betap IN te,pr
      IMPLICIT NONE
      Use(Dim)
      Use(Comtra)
      Use(Selec)
      Use(Conduc)
      Use(Compla)
      Use(Coefeq)
      Use(Xpoint_indices)
      Use(RZ_grid_info)
      integer ifld
      real bpolmin
c ... fcdif as pandf uses it (T481, I1): with isbohmcalc = 2 the reciprocal
c ... average below already holds the constant diffusivities, so their
c ... separate fcdif part is off. The input fcdif itself is never written
c ... here (it was set to 0 and stayed 0, also for later isbohmcalc /= 2).
      fcdifu = fcdif
      if (nisp .ge. 1 .and. facbni+facbup+facbee+facbei>0 .and.
     .    isbohmcalc .eq. 2) fcdifu = 0.
c ... Calculate the Bohm diffusion rates (units are m**2/s)
      do ifld = 1, nisp
       if (facbni+facbup+facbee+facbei>0 .and. isbohmcalc>0) then
         call co_diff_bohm(i1omp, i6omp, j1omp1, j6omp, ifld, te,
     .        kybohm, kxbohm, dif_use, dif2_use, tray_use, kye_use,
     .        kyi_use, dutm_use)
c ...    isbohmcalc = 2: calc. recip. average with const D
         if (isbohmcalc.eq.2)
     .      call co_diff_bohmave(i1omp, i6omp, j1omp1, j6omp, ifld,
     .           dif_use, dif2_use, tray_use, kye_use, kyi_use,
     .           dutm_use)
       endif
c ... If isbohmcalc=3, then give (B0/B)**inbdif profile to diff
       if (isbohmcalc==3) then  # use inbtdif, inbpdif for btot, bpol scaling
         bpolmin = bpol(ixpt2(1)-ixbpmin,iysptrx,0)
         call co_diff_bscal(i1omp, i6omp, j1omp1, j6omp, ifld, bpolmin,
     .        dif_use, difp_use, dif2_use, tray_use, kye_use, kyi_use,
     .        dutm_use, vy_use)
       endif
      enddo  # loop over species lfld

c ,,, Add diffusion propto betap**iexpbp and (B0/B)**inbdif (as for isbohmcalc=3)
      if (isdifbetap == 1) then
       do ifld = 1, nisp
         if(zi(ifld) > 0.) then
           bpolmin = bpol(ixpt2(1)-ixbpmin,iysptrx,0)
           call co_diff_betap(i1omp, i6omp, j1omp1, j6omp, ifld,
     .          bpolmin, pr, betap, dif_use, difp_use, dif2_use,
     .          tray_use, trax_use, kye_use, kyi_use, kxe_use, kxi_use,
     .          dutm_use, vy_use)
         endif
       enddo
      endif   # test on isdifbetap

      END SUBROUTINE calc_plasma_diffusivities


      SUBROUTINE co_diff_bohm(ixs, ixe, iys, iye, ifld, te, kybohm,
     .     kxbohm, dif_use, dif2_use, tray_use, kye_use, kyi_use,
     .     dutm_use)
c     The Bohm diffusivities on the y-faces (kybohm) and x-faces (kxbohm)
c     and the diffusivities of species ifld that the facb* factors give
c     from them (isbohmcalc > 0). kye_use and kyi_use carry no species
c     index: every species call writes the same values
c REACH kybohm <- te x 0:0 y 0:+1
c REACH kxbohm <- te x 0:+1 y 0:0
c REACH dif_use <- te x 0:0 y 0:+1
c REACH dif2_use <- te x 0:+1 y 0:0
c REACH tray_use <- te x 0:0 y 0:+1
c REACH kye_use <- te x 0:0 y 0:+1
c REACH kyi_use <- te x 0:0 y 0:+1
c REACH dutm_use <- te x 0:0 y 0:+1
      implicit none
      use Dim, only: nx, ny, nisp
      use Bfield, only: btot
      use Comtra, only: facbni, facbni2, facbup, facbee, facbei
      use Phyvar, only: ev
      use Selec, only: ixp1
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(in) :: te(0:nx+1,0:ny+1)
      real, intent(inout) :: kybohm(0:nx+1,0:ny+1)
      real, intent(inout) :: kxbohm(0:nx+1,0:ny+1)
      real, intent(inout) :: dif_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: dif2_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: tray_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: kye_use(0:nx+1,0:ny+1)
      real, intent(inout) :: kyi_use(0:nx+1,0:ny+1)
      real, intent(inout) :: dutm_use(0:nx+1,0:ny+1,1:nisp)
      integer iy, iyp1, ix, ix1
         do iy = iys, iye
            iyp1 = min(ny+1, iy+1)
            do ix = ixs, ixe
               ix1 = ixp1(ix,iy)
               kybohm(ix,iy) = (te(ix,iy)+te(ix,iyp1)) /
     .                        (16*ev*(btot(ix,iy)+btot(ix,iyp1)))
               kxbohm(ix,iy) = (te(ix,iy)+te(ix1,iy)) /
     .                        (16*ev*(btot(ix,iy)+btot(ix1,iy)))
               dif_use(ix,iy,ifld)  = facbni*kybohm(ix,iy)
               dif2_use(ix,iy,ifld) = facbni2*kxbohm(ix,iy)
               tray_use(ix,iy,ifld)  = facbup*kybohm(ix,iy)
               kye_use(ix,iy)  = facbee*kybohm(ix,iy)
               kyi_use(ix,iy)  = facbei*kybohm(ix,iy)
	       dutm_use(ix,iy,ifld) = kybohm(ix,iy)
            enddo
         enddo
      return
      END SUBROUTINE co_diff_bohm


      SUBROUTINE co_diff_bohmave(ixs, ixe, iys, iye, ifld, dif_use,
     .     dif2_use, tray_use, kye_use, kyi_use, dutm_use)
c     isbohmcalc = 2: the reciprocal average of the Bohm diffusivities
c     (in place, cell-local) with the constant ones
      implicit none
      use Dim, only: nx, ny, nisp
      use Comtra, only: difni, difni2, travis, kye, kyi, difutm
      use Share, only: cutlo
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(inout) :: dif_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: dif2_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: tray_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: kye_use(0:nx+1,0:ny+1)
      real, intent(inout) :: kyi_use(0:nx+1,0:ny+1)
      real, intent(inout) :: dutm_use(0:nx+1,0:ny+1,1:nisp)
      integer iy, ix
      real t0, t1
      real ave
      ave(t0,t1) = 2*t0*t1 / (cutlo+t0+t1)
           do iy = iys, iye
             do ix = ixs, ixe
               dif_use(ix,iy,ifld)  = 0.5*ave(difni(ifld),  dif_use(ix,iy,ifld))
               dif2_use(ix,iy,ifld) = 0.5*ave(difni2(ifld), dif2_use(ix,iy,ifld))
               tray_use(ix,iy,ifld)  = 0.5*ave(travis(ifld), tray_use(ix,iy,ifld))
               kye_use(ix,iy)  = 0.5*ave(kye, kye_use(ix,iy))
               kyi_use(ix,iy)  = 0.5*ave(kyi, kyi_use(ix,iy))
               dutm_use(ix,iy,ifld)  = 0.5*ave(difutm(1), dutm_use(ix,iy,ifld))
             enddo
           enddo
      return
      END SUBROUTINE co_diff_bohmave


      SUBROUTINE co_diff_bscal(ixs, ixe, iys, iye, ifld, bpolmin,
     .     dif_use, difp_use, dif2_use, tray_use, kye_use, kyi_use,
     .     dutm_use, vy_use)
c     isbohmcalc = 3: the radial profiles difniv, ... scaled by
c     (B0/B)**inbtdif (Bp0/Bp)**inbpdif. Reads only static inputs (the
c     field and the profiles), so it has no REACH line
      implicit none
      use Dim, only: nx, ny, nisp
      use Aux, only: ixmp
      use Bfield, only: btot
      use Comtra, only: difniv, difprv, difniv2, travisv, kyev, kyiv
      use Comtra, only: difutmv, vconyv, inbtdif, inbpdif
      use RZ_grid_info, only: bpol
      use Selec, only: ixp1
      use Xpoint_indices, only: iysptrx
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(in) :: bpolmin
      real, intent(inout) :: dif_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: difp_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: dif2_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: tray_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: kye_use(0:nx+1,0:ny+1)
      real, intent(inout) :: kyi_use(0:nx+1,0:ny+1)
      real, intent(inout) :: dutm_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: vy_use(0:nx+1,0:ny+1,1:nisp)
      integer iy, ix, ix1
      real bscalf
         do iy = iys, iye
            do ix = ixs, ixe
              ix1 = ixp1(ix,iy)
	      bscalf=((.5*(btot(ixmp,iysptrx)/btot(ix,iy)) +
     .               .5*(btot(ixmp,iysptrx)/btot(ix1,iy)))**inbtdif)
     .       * ((bpol(ixmp,iysptrx,3)+bpol(ixmp,iysptrx,4))/
     .          (bpol(ix,iy,3)+bpol(ix,iy,4)+bpolmin))**inbpdif
	      dif_use(ix,iy,ifld)  = difniv(iy,ifld)*bscalf
	      difp_use(ix,iy,ifld) = difprv(iy,ifld)*bscalf
              dif2_use(ix,iy,ifld) = difniv2(iy,ifld)*bscalf
              tray_use(ix,iy,ifld)  = travisv(iy,ifld)*bscalf
              kye_use(ix,iy)  = kyev(iy)*bscalf
              kyi_use(ix,iy)  = kyiv(iy)*bscalf
              dutm_use(ix,iy,ifld) = difutmv(iy,ifld)*bscalf
	      vy_use(ix,iy,ifld) = vconyv(iy,ifld)*bscalf
            enddo
         enddo
      return
      END SUBROUTINE co_diff_bscal


      SUBROUTINE co_diff_betap(ixs, ixe, iys, iye, ifld, bpolmin, pr,
     .     betap, dif_use, difp_use, dif2_use, tray_use, trax_use,
     .     kye_use, kyi_use, kxe_use, kxi_use, dutm_use, vy_use)
c     isdifbetap = 1: the poloidal beta from the cell pressure, and the
c     diffusivities of isbohmcalc = 3 plus the *facbp*betap**iexpbp
c     parts
c REACH betap <- pr x 0:0 y 0:0
c REACH dif_use <- pr x 0:0 y 0:0
c REACH dif2_use <- pr x 0:0 y 0:0
c REACH tray_use <- pr x 0:0 y 0:0
c REACH trax_use <- pr x 0:0 y 0:0
c REACH kye_use <- pr x 0:0 y 0:0
c REACH kyi_use <- pr x 0:0 y 0:0
c REACH kxe_use <- pr x 0:0 y 0:0
c REACH kxi_use <- pr x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp
      use Aux, only: ixmp
      use Bfield, only: btot
      use Comtra, only: difniv, difprv, difniv2, travisv, kyev, kyiv
      use Comtra, only: difutmv, vconyv, inbtdif, inbpdif, iexpbp
      use Comtra, only: dfacbp, trfacbp, kefacbp, kifacbp
      use Phyvar, only: pi
      use RZ_grid_info, only: bpol
      use Selec, only: ixp1
      use Xpoint_indices, only: iysptrx
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(in) :: bpolmin
      real, intent(in) :: pr(0:nx+1,0:ny+1)
      real, intent(inout) :: betap(0:nx+1,0:ny+1)
      real, intent(inout) :: dif_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: difp_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: dif2_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: tray_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: trax_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: kye_use(0:nx+1,0:ny+1)
      real, intent(inout) :: kyi_use(0:nx+1,0:ny+1)
      real, intent(inout) :: kxe_use(0:nx+1,0:ny+1)
      real, intent(inout) :: kxi_use(0:nx+1,0:ny+1)
      real, intent(inout) :: dutm_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: vy_use(0:nx+1,0:ny+1,1:nisp)
      integer iy, ix, ix1
      real bpfac, bscalf
           do iy = iys, iye
             do ix = ixs, ixe
               ix1 = ixp1(ix,iy)
               betap(ix,iy) = 8.*pi*1.e-7*pr(ix,iy)/bpol(ix,iy,0)**2
               bpfac = betap(ix,iy)**iexpbp
 	       bscalf = ((.5*(btot(ixmp,iysptrx)/btot(ix,iy)) +
     .                   .5*(btot(ixmp,iysptrx)/btot(ix1,iy)))**inbtdif)
     .                  * ((bpol(ixmp,iysptrx,3)+bpol(ixmp,iysptrx,4))/
     .                   (bpol(ix,iy,3)+bpol(ix,iy,4)+bpolmin))**inbpdif
	       dif_use(ix,iy,ifld)  = difniv(iy,ifld)*bscalf +
     .                                                    dfacbp*bpfac
	       difp_use(ix,iy,ifld) = difprv(iy,ifld)*bscalf
               dif2_use(ix,iy,ifld) = difniv2(iy,ifld)*bscalf +
     .                                                    dfacbp*bpfac
               tray_use(ix,iy,ifld)  = travisv(iy,ifld)*bscalf +
     .                                                   trfacbp*bpfac
               trax_use(ix,iy,ifld) = trfacbp*bpfac
               kye_use(ix,iy)  = kyev(iy)*bscalf +  kefacbp*bpfac
               kyi_use(ix,iy)  = kyiv(iy)*bscalf + kifacbp*bpfac
               kxe_use(ix,iy) = kefacbp*bpfac
               kxi_use(ix,iy) = kifacbp*bpfac
               dutm_use(ix,iy,ifld) = difutmv(iy,ifld)*bscalf
	       vy_use(ix,iy,ifld) = vconyv(iy,ifld)*bscalf
             enddo
           enddo
      return
      END SUBROUTINE co_diff_betap


      SUBROUTINE calc_elec_velocities
c     Stage 13 (T482 M3): the electron velocities (co_vel_e), in today's
c     order: vex and vey zeroed, upe from the ion velocities and the
c     current (not with isimpon = 5, where mombal gives upe), vex, vey
c     from the ion radial velocities and the radial current, then vey at
c     the walls (isnewpot = 1, isybdrywd = 1)
c STAGE 13 OUT vex,vey,upe IN upe,ni,upi,ne,fqp,v2ce,ve2cb,ve2cd,vytan,vy,niy0,niy1,fqy,ney0,ney1,veycb,vydd,vyce
      IMPLICIT NONE
      Use(Selec)
      Use(Compla)
      Use(Imprad)
      Use(Dim)
      Use(Comtra)
      Use(Comflo)
      Use(UEpar)
      real afqp

      call co_vel_e_zero(i1momp, i6omp, j1omp1, j6omp, vex, vey)

      if (isimpon.ne.5) then    # have upe from mombal
         afqp = 1.
         if (isimpon.eq.6 .or. isimpon.eq.7) afqp = fupe_cur  #allows gradual fix for old cases
         call co_vel_e_upe(i1momp, i6omp, j1omp1, j6omp, afqp, ni, upi,
     .        ne, fqp, upe)
      end if

      call co_vel_e_vex(i1momp, i6omp, j1omp1, j6omp, upe, v2ce, ve2cb,
     .     ve2cd, vytan, vex)

      call co_vel_e_vey(i1momp, i6omp, j1omp1, j5omp, vy, niy0, niy1,
     .     fqy, ney0, ney1, vey)

c ... if isnewpot=0, vey(,0) needs to be redone since fqy(,0)=0
c ... If isybdrywd = 1, make vey diffusive, just like vy
      if (isnewpot==1 .or. isybdrywd == 1)
     .   call bc_vel_e_vey(i1momp, i6omp, veycb, vydd, vyce, vey)

      END SUBROUTINE calc_elec_velocities


      SUBROUTINE co_vel_e_zero(ixs, ixe, iys, iye, vex, vey)
c     vex and vey zeroed on the range (the rows of vey above the y faces
c     that co_vel_e_vey fills stay zero)
      implicit none
      use Dim, only: nx, ny
      integer, intent(in) :: ixs, ixe, iys, iye
      real, intent(inout) :: vex(0:nx+1,0:ny+1)
      real, intent(inout) :: vey(0:nx+1,0:ny+1)
      integer iy, ix
       do iy = iys, iye
         do ix = ixs, ixe
            vex(ix,iy) = 0.
            vey(ix,iy) = 0.
          end do
        end do
      return
      END SUBROUTINE co_vel_e_zero


      SUBROUTINE co_vel_e_upe(ixs, ixe, iys, iye, afqp, ni, upi, ne, fqp,
     .     upe)
c     The parallel electron velocity at the x faces from the ion
c     velocities upi and the current fqp (scaled by afqp: fupe_cur with
c     isimpon = 6, 7, else 1), the charge-weighted sum in species order
c REACH upe <- ni x 0:+1 y 0:0 ; upi x 0:0 y 0:0 ; ne x 0:+1 y 0:0 ; fqp x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, nfsp
      use Selec, only: ixp1
      use Compla, only: zi
      use Comgeo, only: rrv, sx
      use Phyvar, only: qe
      integer, intent(in) :: ixs, ixe, iys, iye
      real, intent(in) :: afqp
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: upi(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ne(0:nx+1,0:ny+1)
      real, intent(in) :: fqp(0:nx+1,0:ny+1)
      real, intent(inout) :: upe(0:nx+1,0:ny+1)
      integer iy, ix, ifld, ix1

      do iy = iys, iye    #iys1, iyf6
         do ix = ixs, ixe
            upe(ix,iy) = 0.
         enddo
      enddo

      do ifld = 1, nfsp
         do iy = iys, iye    #iys1, iyf6
	    do ix = ixs, ixe
               ix1 = ixp1(ix,iy)
	       upe(ix,iy) = upe(ix,iy) + upi(ix,iy,ifld)*zi(ifld)*0.5*
     .                      ( ni(ix,iy,ifld)+ni(ix1,iy,ifld) )
            enddo
         enddo
        end do
      do iy = iys, iye    #iys1, iyf6
         do ix = ixs, ixe
            ix1 = ixp1(ix,iy)
	    upe(ix,iy) = (upe(ix,iy) -afqp*fqp(ix,iy)/
     .                               (rrv(ix,iy)*sx(ix,iy)*qe))/
     .                             (0.5*( ne(ix,iy)+ne(ix1,iy) ))
         enddo
      enddo
      return
      END SUBROUTINE co_vel_e_upe


      SUBROUTINE co_vel_e_vex(ixs, ixe, iys, iye, upe, v2ce, ve2cb,
     .     ve2cd, vytan, vex)
c     The poloidal electron velocity at the x faces: upe's projection plus
c     the ExB, grad-B and diamagnetic drifts (cf2ef, cf2bf, cf2dd; ExB the
c     same for all species, species 1's), minus vytan
c REACH vex <- upe x 0:0 y 0:0 ; v2ce x 0:0 y 0:0 ; ve2cb x 0:0 y 0:0 ; ve2cd x 0:0 y 0:0 ; vytan x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp
      use Selec, only: ixp1
      use Comgeo, only: rrv
      use Coefeq, only: cf2ef, cf2bf, cf2dd
      use Bfield, only: bfacxrozh, rbfbt
      integer, intent(in) :: ixs, ixe, iys, iye
      real, intent(in) :: upe(0:nx+1,0:ny+1)
      real, intent(in) :: v2ce(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ve2cb(0:nx+1,0:ny+1)
      real, intent(in) :: ve2cd(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: vytan(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: vex(0:nx+1,0:ny+1)
      integer iy, ix, ix1
      do iy = iys, iye   # ExB same all species;if cf2dd=1, no imp yet
	    do ix = ixs, ixe
            ix1 = ixp1(ix,iy)
            vex(ix,iy) = upe(ix,iy)*rrv(ix,iy) +
     .                   (cf2ef*v2ce(ix,iy,1) + cf2bf*ve2cb(ix,iy) +
     .                         cf2dd*bfacxrozh(ix,iy)*ve2cd(ix,iy,1) ) *
     .                           0.5*(rbfbt(ix,iy) + rbfbt(ix1,iy)) -
     .                                               vytan(ix,iy,1)

        end do
       end do
      return
      END SUBROUTINE co_vel_e_vex


      SUBROUTINE co_vel_e_vey(ixs, ixe, iys, iye, vy, niy0, niy1, fqy,
     .     ney0, ney1, vey)
c     The radial electron velocity at the y faces from the ions' radial
c     velocities (charge-weighted, in species order) and the radial
c     current fqy (cfjve); vey is zero on entry (co_vel_e_zero)
c REACH vey <- vy x 0:0 y 0:0 ; niy0 x 0:0 y 0:0 ; niy1 x 0:0 y 0:0 ; fqy x 0:0 y 0:0 ; ney0 x 0:0 y 0:0 ; ney1 x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, nfsp
      use Compla, only: zi
      use Comgeo, only: sy
      use Phyvar, only: qe
      use Coefeq, only: cfjve
      integer, intent(in) :: ixs, ixe, iys, iye
      real, intent(in) :: vy(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: niy0(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: niy1(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: fqy(0:nx+1,0:ny+1)
      real, intent(in) :: ney0(0:nx+1,0:ny+1)
      real, intent(in) :: ney1(0:nx+1,0:ny+1)
      real, intent(inout) :: vey(0:nx+1,0:ny+1)
      integer iy, ix, ifld
      do ifld = 1, nfsp
	 do iy = iys, iye
	    do  ix = ixs, ixe   # grad_B will be ok as next fqy is subtr.
	       vey(ix,iy) = vey(ix,iy) + vy(ix,iy,ifld)*zi(ifld)*0.5*
     .                      ( niy0(ix,iy,ifld)+niy1(ix,iy,ifld) )
          end do
         end do
        end do

        do iy = iys, iye
	     do ix = ixs, ixe
	      vey(ix,iy) = (vey(ix,iy)-cfjve*fqy(ix,iy)/(sy(ix,iy)*qe))/
     .                    (0.5*( ney0(ix,iy)+ney1(ix,iy) ))
         end do
        end do
      return
      END SUBROUTINE co_vel_e_vey


      SUBROUTINE bc_vel_e_vey(ixs, ixe, veycb, vydd, vyce, vey)
c     vey at the walls: with isnewpot = 1 the face iy = 0 from the drifts
c     (fqy(,0) = 0 there); with isybdrywd = 1 the faces iy = 0 and ny of
c     the material-wall columns (matwalli, matwallo) diffusive, like vy
c REACH vey <- veycb x 0:0 y 0:0 ; vydd x 0:0 y 0:0 ; vyce x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp
      use UEpar, only: isnewpot, isybdrywd
      use Coefeq, only: cfybf, cfyef
      use Bcond, only: matwalli, matwallo
      integer, intent(in) :: ixs, ixe
      real, intent(in) :: veycb(0:nx+1,0:ny+1)
      real, intent(in) :: vydd(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: vyce(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: vey(0:nx+1,0:ny+1)
      integer ix
c ... if isnewpot=0, vey(,0) needs to be redone since fqy(,0)=0
      if (isnewpot==1) then
        do ix = ixs, ixe  # ExB vyce same all species
          vey(ix,0) = cfybf*veycb(ix,0) + vydd(ix,0,1) +
     .                cfyef*vyce(ix,0,1)
        enddo
      endif

c ... If isybdrywd = 1, make vey diffusive, just like vy
      if (isybdrywd == 1) then  #make vy diffusive in wall cells
        do ix = ixs, ixe
          if (matwalli(ix) > 0) vey(ix,0)  = vydd(ix,0,1)
          if (matwallo(ix) > 0) vey(ix,ny) = vydd(ix,ny,1)
        enddo
      endif
      return
      END SUBROUTINE bc_vel_e_vey



      SUBROUTINE calc_plasma_viscosities
c     Stage 17: the viscosities (T482 M1), per species in today's order:
c     the inertial atoms (co_vis_atom), then the charged species
c     (co_vis_ion), on the non-OpenMP range i1..i6, j1..j6 as before
c STAGE 17 OUT visx,visy,w,ctaui,nuii,nuiistar,visxneo,ktneo,alfneo,k2neo IN ni,nm,up,tg,ng,ti,upi,loglambda,eta1,tray_use,trax_use
      IMPLICIT NONE
      Use(Dim)
      Use(UEpar)
      Use(Compla)
      Use(Selec)
      Use(Coefeq)
      Use(Conduc)
      Use(Wkspace)
      integer ifld
*****************************************************************
*  Other physics coefficients. (old PHYVIS)
*****************************************************************

* -- loop over species number --

      do ifld = 1, nfsp

c
c     neutral viscosity for isupgon=1
c
c  Logic here is specialized; only ifld=2 (igsp=1) has viscosity calc.
c  If more neutral species have full parallel mom eqn, need to redo loops
         if(isupgon(1) .eq. 1 .and. zi(ifld) .eq. 0)then
            call co_vis_atom(i1, i6, j1, j6, ifld, ni, nm, up, tg, ng,
     .                       visx, visy)
         endif
c
c
       if(zi(ifld) > 1.e-20) then
          call co_vis_ion(i1, i6, j1, j6, ifld, fcdifu, ni, nm, ti, upi,
     .         loglambda, eta1, tray_use, trax_use, w, ctaui, visx,
     .         visy, nuii, nuiistar, visxneo, ktneo, alfneo, k2neo)
       endif      # test if zi(ifld) > 1.e-20
        end do    # large loop for ifld = 1, nfsp


      END SUBROUTINE calc_plasma_viscosities


      SUBROUTINE co_vis_atom(ixs, ixe, iys, iye, ifld, ni, nm, up, tg,
     .     ng, visx, visy)
c     The inertial atoms' viscosities (isupgon(1) = 1, the zi = 0 slot
c     ifld): visx flux-limited on the up difference to the left, visy at
c     the corner (ix+1/2, iy+1/2) of the y-face from the four cells'
c     tg, nm and densities; isqshcons = 1 limits the flux cony carries.
c     qfl, csh, qsh are locals (were UEpar threadprivate scratch, T482
c     M1); ueinit refuses isgxvon outside 0, 1, where qsh was unset
c REACH visx <- tg x 0:0 y 0:0 ; nm x 0:0 y 0:0 ; ni x 0:0 y 0:0 ; ng x 0:0 y 0:0 ; up x -1:0 y 0:0
c REACH visy <- tg x 0:+1 y 0:+1 ; nm x 0:+1 y 0:+1 ; ni x 0:+1 y 0:+1 ; ng x 0:+1 y 0:+1 ; up x 0:0 y 0:+1
c REACH visy <- up x -1:+1 y 0:+1 if isqshcons == 1 and isnonog == 1
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      use Coefeq, only: isvisxn_old, lgvmax, cfvisxn, cfvisyn
      use Coefeq, only: cfanomvisxg, cfanomvisyg
      use Comgeo, only: rr, gx, gxf, gy, gyf
      use Compla, only: mi
      use Comtra, only: sigcx, rnn2cx, kelhihg, kelhghg, kelhmhg
      use Comtra, only: flgamvg, flalfvgxa, flalfvgx, flalfvgya, travis
      use Noggeo, only: fxm, fx0, fxp, fxmy, fxpy
      use Phyvar, only: ev
      use Selec, only: ixm1, ixp1
      use Share, only: cutlo, isnonog
      use UEpar, only: tgmin, ishymol, isgxvon, isqshcons, ishavisy
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: nm(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: tg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: visx(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: visy(0:nx+1,0:ny+1,1:nisp)
      real flxlimplv   # T439
      integer iy, iyp1, ix, ix1, ix2, ix3
      real vtn, lmfpn, lmfppar, lmfpperp, rrfac, tgupyface, nmxface,
     .  ngupyface, n1upyface, ng2upyface, t0, a, gmean, py0, py1
      real qfl, csh, qsh   # scratch (were UEpar threadprivate, T482 M1)
      real ave
      ave(t0,a) = 2*t0*a / (cutlo+t0+a)
            do iy = iys, iye
               iyp1 = min(iy+1,ny+1)
               do ix = ixs, ixe
c
                  ix1 = ixm1(ix,iy)
                  vtn = sqrt(max(tg(ix,iy,1),tgmin*ev)/mi(ifld))
 		  qfl = flxlimplv(ix,iy,flalfvgxa(ix),flalfvgx)*nm(ix,iy,ifld)*vtn**2
                  if(isvisxn_old == 1) then
                    lmfpn = 1./(sigcx * 
     .                          (ni(ix,iy,1) + rnn2cx*ni(ix,iy,ifld)))
c ... rrfac was unset here, read at the y-face below (T451): 1 per bbb.v,
c     so y takes lmfppar, no sigcx (V7.06 used sigcx; owner question)
                    rrfac = 1.
                  elseif(isvisxn_old==0 .and. ishymol==0) then
                    lmfppar = vtn/(kelhihg*ni(ix,iy,1) +
     .                                         kelhghg*ni(ix,iy,ifld))
                    lmfpperp = vtn/( vtn*sigcx*ni(ix,iy,1) + 
     .                      kelhihg*ni(ix,iy,1)+kelhghg*ni(ix,iy,ifld) )
                    rrfac = rr(ix,iy)*rr(ix,iy)
                    lmfpn = lmfppar*rrfac + lmfpperp*(1-rrfac)
                  else   # (isvisxn_old=0 .and. ishymol=1) then #with mols
                    lmfppar = vtn/(kelhihg*ni(ix,iy,1) +
     .                     kelhghg*ni(ix,iy,ifld) + kelhmhg*ng(ix,iy,2))
                    lmfpperp = vtn/( vtn*sigcx*ni(ix,iy,1) + 
     .                     kelhihg*ni(ix,iy,1) +kelhghg*ni(ix,iy,ifld) +
     .                     kelhmhg*ng(ix,iy,2) )
                    rrfac = rr(ix,iy)*rr(ix,iy)
                    lmfpn = lmfppar*rrfac + lmfpperp*(1-rrfac)
                  endif
                  csh = lmfpn*nm(ix,iy,ifld)*vtn*
     .                                      lgvmax/(lgvmax + lmfpn)  
                  if (isgxvon .eq. 0) then 
                    qsh = csh * (up(ix1,iy,ifld)-up(ix,iy,ifld))
     .                                         *gx(ix,iy)
                  elseif (isgxvon .eq. 1) then
                    qsh = csh * (up(ix1,iy,ifld)-up(ix,iy,ifld))
     .                *2*gxf(ix,iy)*gxf(ix1,iy)/(gxf(ix,iy)+gxf(ix1,iy))
                  endif
                  visx(ix,iy,ifld)= cfvisxn*csh/ 
     .               (1 + (abs(qsh/(qfl+cutlo))**flgamvg))**(1./flgamvg)
     .               + cfanomvisxg*travis(ifld)*nm(ix,iy,ifld)

c    Now do y-direction; use ni on up y-face
                  ix2 = ixp1(ix,iy)
c ... the corner's upper right cell is the one above ix2 (T304 Q5): at a cut
c     ixp1(ix,iyp1) does not touch ix2; elsewhere it is the same cell
                  ix3 = ix2
                  tgupyface = 0.25*( tg(ix,iy,1)+
     .                         tg(ix,iyp1,1)+tg(ix2,iy,1)+
     .                         tg(ix3,iyp1,1) )
                  vtn = sqrt(max(tgupyface,tgmin*ev)/mi(ifld))
c ... the anomalous term sits at the corner too: four-cell mean of nm (T303)
                  nmxface = 0.25*( nm(ix,iy,ifld)+nm(ix,iyp1,ifld)+
     .                             nm(ix2,iy,ifld)+nm(ix3,iyp1,ifld) )
                  ngupyface = 0.25*( ni(ix,iy,ifld)+
     .                         ni(ix,iyp1,ifld)+ni(ix2,iy,ifld)+
     .                         ni(ix3,iyp1,ifld) )
                  n1upyface = 0.25*( ni(ix,iy,1)+
     .                         ni(ix,iyp1,1)+ni(ix2,iy,1)+
     .                         ni(ix3,iyp1,1) )
                  if(ishymol == 0) then
                    lmfppar = vtn/(kelhihg*n1upyface +
     .                                         kelhghg*ngupyface)
                    lmfpperp = vtn/( vtn*sigcx*n1upyface + 
     .                      kelhihg*n1upyface+kelhghg*ngupyface )
                    lmfpn = lmfppar*rrfac + lmfpperp*(1-rrfac)
                  else  # ishymol=1
                    ng2upyface = 0.25*( ng(ix,iy,2)+
     .                         ng(ix,iyp1,2)+ng(ix2,iy,2)+
     .                         ng(ix3,iyp1,2) )
c ... atom-atom collisions with the atom density at the face (T450;
c     was n1upyface, the ion density). The parentheses keep this sum from
c     sharing kelhihg*n1upyface + kelhghg*ngupyface with the ishymol = 0
c     branch: shared, -O3 hoists it and ishymol = 0 moves by round-off
                    lmfppar = vtn/(kelhihg*n1upyface +
     .                (kelhghg*ngupyface + kelhmhg*ng2upyface))
                    lmfpperp = vtn/( vtn*sigcx*n1upyface + 
     .                     kelhihg*n1upyface +kelhghg*ngupyface +
     .                     kelhmhg*ng2upyface )
                    lmfpn = lmfppar*rrfac + lmfpperp*(1-rrfac)
                  endif
        
                  csh = lmfpn*ngupyface*mi(ifld)*vtn*
     .                                      lgvmax/(lgvmax + lmfpn)  

 		  qfl = flalfvgya(iy)*ngupyface*mi(ifld)*vtn**2
                  qsh = csh * (up(ix,iy,ifld)-up(ix,iyp1,ifld)) * 
     .                                                        gyf(ix,iy)
c ... isqshcons = 1 (T478, T303-2): limit the flux cony carries, not the
c     orthogonal difference: the metric is cony's mean of gy over the
c     face's four cells and the difference fd2tra's (non-orthogonal with
c     isnonog = 1), so a flux the limiter sees is the one it limits.
c     As fd2tra, the density-cell weights fxm.. are used for up (which sits
c     at ix+1/2; Noggeo's velocity weights fxmv.. are not used there either);
c     the meth-3 face values (methu's y digit 6-8 interpolate logs instead),
c     and without cfaccony (ishavisy = 0)
                  if (isqshcons .eq. 1 .and. iy .le. ny) then
                     if (ishavisy .eq. 1) then
                        gmean = 0.5*(ave(gy(ix,iy), gy(ix,iy+1)) +
     .                               ave(gy(ix2,iy), gy(ix2,iy+1)))
                     else
                        gmean = 0.25*(gy(ix,iy) + gy(ix,iy+1) +
     .                                gy(ix2,iy) + gy(ix2,iy+1))
                     endif
                     if (isnonog .eq. 1) then
                        py0 = fxm (ix,iy,0)*up(ixm1(ix,iy)  ,iy  ,ifld) +
     .                        fx0 (ix,iy,0)*up(ix           ,iy  ,ifld) +
     .                        fxp (ix,iy,0)*up(ixp1(ix,iy)  ,iy  ,ifld) +
     .                        fxmy(ix,iy,0)*up(ixm1(ix,iy+1),iy+1,ifld) +
     .                        fxpy(ix,iy,0)*up(ixp1(ix,iy+1),iy+1,ifld)
                        py1 = fxm (ix,iy,1)*up(ixm1(ix,iy+1),iy+1,ifld) +
     .                        fx0 (ix,iy,1)*up(ix           ,iy+1,ifld) +
     .                        fxp (ix,iy,1)*up(ixp1(ix,iy+1),iy+1,ifld) +
     .                        fxmy(ix,iy,1)*up(ixm1(ix,iy)  ,iy  ,ifld) +
     .                        fxpy(ix,iy,1)*up(ixp1(ix,iy)  ,iy  ,ifld)
                     else
                        py0 = up(ix,iy,ifld)
                        py1 = up(ix,iy+1,ifld)
                     endif
                     qsh = csh * (py0 - py1) * gmean
                  endif
                  visy(ix,iy,ifld)= cfvisyn*csh / 
     .               (1 + (abs(qsh/(qfl+cutlo))**flgamvg))**(1./flgamvg)
     .               + cfanomvisyg*travis(ifld)*nmxface
c
            end do
        end do
      return
      END SUBROUTINE co_vis_atom


      SUBROUTINE co_vis_ion(ixs, ixe, iys, iye, ifld, fcdifu, ni, nm,
     .     ti, upi, loglambda, eta1, tray_use, trax_use, w, ctaui, visx,
     .     visy, nuii, nuiistar, visxneo, ktneo, alfneo, k2neo)
c     The viscosities of charged species ifld: Braginskii's parallel
c     viscosity (with the trax_use part), flux-limited on the upi
c     difference to the left, its neoclassical factors, and the
c     radial viscosity. w is work: the charge-weighted density sum.
c     csh, msh, mfl are locals (were UEpar threadprivate, T482 M1)
c REACH w <- ni x 0:0 y 0:0
c REACH ctaui <- loglambda x -1:0 y 0:0
c REACH visx <- ni x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; nm x 0:0 y 0:0 ; loglambda x -1:0 y 0:0 ; upi x -1:0 y 0:0 ; trax_use x 0:0 y 0:0
c REACH nuii <- ni x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; loglambda x -1:0 y 0:0
c REACH nuiistar <- ni x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; loglambda x -1:0 y 0:0
c REACH visxneo <- ni x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; loglambda x -1:0 y 0:0
c REACH ktneo <- ni x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; loglambda x -1:0 y 0:0
c REACH alfneo <- ni x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; loglambda x -1:0 y 0:0
c REACH k2neo <- ni x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; loglambda x -1:0 y 0:0
c REACH visy <- tray_use x 0:0 y 0:0 ; nm x 0:0 y 0:0 ; eta1 x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp
      use Comgeo, only: rr, vol, gx, gxf, epsneo, lconneo
      use Compla, only: mi, zi
      use Comtra, only: parvis, travis, flalfv, flgamv
      use Phyvar, only: ev, mp
      use Selec, only: ixm1
      use UEpar, only: coef, convis, afix, temin, isgxvon
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(in) :: fcdifu
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: nm(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ti(0:nx+1,0:ny+1)
      real, intent(in) :: upi(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: loglambda(0:nx+1,0:ny+1)
      real, intent(in) :: eta1(0:nx+1,0:ny+1)
      real, intent(in) :: tray_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: trax_use(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: w(0:nx+1,0:ny+1)
      real, intent(inout) :: ctaui(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: visx(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: visy(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: nuii(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: nuiistar(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: visxneo(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: ktneo(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: alfneo(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: k2neo(0:nx+1,0:ny+1,1:nisp)
      integer iy, ix, ix1, jfld
      real tv, tv2, a, epstmp, visxtmp, rt2nus, t0, vtn
      real csh, msh, mfl   # scratch (were UEpar threadprivate, T482 M1)
         do iy = iys, iye
            do ix = ixs, ixe
               w(ix,iy) = 0.0e0
            end do
        end do

         do jfld = 1, nisp
            tv = zi(jfld)**2 / sqrt((mi(ifld)+mi(jfld))/(2*mp))
            do iy = iys, iye
               do ix = ixs, ixe
                  w(ix,iy) = w(ix,iy) + tv*ni(ix,iy,jfld)
            end do
          end do
        end do

         do iy = iys, iye
            do ix = ixs, ixe
c ... ctaui is a cell value: loglambda (an x-face value) averaged over the
c     cell's two x-faces, as eqp does (T302)
               ctaui(ix,iy,ifld) = 2.1e13/(0.5*(loglambda(ix,iy)
     .                     +loglambda(ixm1(ix,iy),iy))*zi(ifld)**2) # mass fac?
               tv2 = ctaui(ix,iy,ifld)/(ev*sqrt(ev))
               if (convis .eq. 0) then
                  a = max (ti(ix,iy), temin*ev)
               else
                  a = afix*ev
               endif
	       epstmp = max(epsneo(ix,iy), 1.e-50)
               visxtmp = tv2 * coef * rr(ix,iy) * rr(ix,iy) *
     .                            a*a*sqrt(a) * ni(ix,iy,ifld)/w(ix,iy)
               visx(ix,iy,ifld) = parvis(ifld)*visxtmp +
     .                            trax_use(ix,iy,ifld)*nm(ix,iy,ifld)
               nuii(ix,iy,ifld) = w(ix,iy)/(tv2*a*sqrt(a))
               nuiistar(ix,iy,ifld) = ( lconneo(ix,iy)*nuii(ix,iy,ifld)/
     .                                 (epstmp**1.5*(2*a/mi(ifld))**0.5)
     .                                           + 1.e-50 )
               visxneo(ix,iy,ifld) = visxtmp*
     .                 (1./(1.+epstmp**(-1.5)/nuiistar(ix,iy,ifld)))*
     .                               (1./(1.+1./nuiistar(ix,iy,ifld)))
               rt2nus = 1.414*nuiistar(ix,iy,ifld)
               ktneo(ix,iy,ifld) = (-0.17 + 1.05*rt2nus**.5 + 
     .                     2.7*rt2nus**2*epstmp**3) / ( 1.+
     .                0.7*rt2nus**.5 + rt2nus**2*epstmp**3 )
               alfneo(ix,iy,ifld) = (8./15.)*(ktneo(ix,iy,ifld) - 1.)*
     .                 (1./(1.+epstmp**(-1.5)/nuiistar(ix,iy,ifld)))*
     .                            ( 1./(1.+1./nuiistar(ix,iy,ifld)) )
               k2neo(ix,iy,ifld) =(.66 + 1.88*epstmp**.5 - 1.54*epstmp)/ 
     .                            (1. + 1.03*rt2nus**.5 + 0.31*rt2nus) +
     .             1.17*epstmp**3*rt2nus/(1. + 0.74*epstmp**1.5*rt2nus)
c...  flux limit the viscosity; beware of using visx(0,iy) and 
c...  visx(nx+1,iy) as they are meaningless when flux limited
               ix1 = ixm1(ix,iy)
               t0 = max (ti(ix,iy), temin*ev)
               vtn = sqrt(t0/mi(ifld))
               mfl = flalfv * nm(ix,iy,ifld) * rr(ix,iy) *
     .               vol(ix,iy) * gx(ix,iy) * (t0/mi(ifld)) 
ccc  Distance between veloc. cell centers:
               if (isgxvon .eq. 0) then     # dx(ix)=1/gx(ix)
                 csh = visx(ix,iy,ifld) * vol(ix,iy) * gx(ix,iy)
     .                            * gx(ix,iy)
               elseif (isgxvon .eq. 1) then # dx(ix)=.5/gxf(ix-1)+.5/gxf(ix)
                 csh = visx(ix,iy,ifld) * vol(ix,iy) * gx(ix,iy)
     .               * 2*gxf(ix,iy)*gxf(ix1,iy)/(gxf(ix,iy)+gxf(ix1,iy))
               endif
ccc 
               msh = abs( csh*(upi(ix1,iy,ifld) - upi(ix,iy,ifld)) )
               visx(ix,iy,ifld) = visx(ix,iy,ifld)
     .               / (1 + (msh/(mfl+1.e-20*msh))**flgamv )**(1/flgamv)
               visy(ix,iy,ifld)=(fcdifu*travis(ifld)+ tray_use(ix,iy,ifld))*
     .                              nm(ix,iy,ifld) +  4*eta1(ix,iy)
            end do
        end do
      return
      END SUBROUTINE co_vis_ion


