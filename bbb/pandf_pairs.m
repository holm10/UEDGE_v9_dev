c!include "bbb.h"
c!include "../com/com.h"
c!include "../mppl.h"
c!include "../sptodp.h"

c-----------------------------------------------------------------------
c     Exchange pairs of the pandf tree (YOLO T481; design:
c     interface-layer.md § 3.3 and § 4.8): one routine per pair, writing
c     both sides, each side with today's expression (D4). The volumetric
c     particle pairs (C4) are called by calc_volumetric_sources (stage 14,
c     bbb/pandf_plasma_continuity.m) on the source region.
c-----------------------------------------------------------------------

      SUBROUTINE xp_ioniz_h(ixs, ixe, iys, iye, ifld, igsp, imirror,
     .     ingb, ngbg, cfdiss, ng, nuiz, psorbgg, psorgc, psorc, psordis,
     .     msor)
c     Hydrogen ionization, ions ifld <-> gas igsp (sides "same", § 4.8):
c     the gas sink psorgc = -ng*nuiz*vol + the background floor psorbgg,
c     the ion source psorc = -psorgc, the dissociation products
c     psordis(,,2) = cfdiss*psorc(,,1) (changed later with ishymol = 1),
c     zero momentum source; the inertial atoms (imirror = 1, slot ifld+1)
c     take the ions' with the opposite sign. Stored and restored in a local
c     evaluation: psorc, psorgc, psordis
c REACH psorbgg <- ng x 0:0 y 0:0 ; nuiz x 0:0 y 0:0
c REACH psorgc <- ng x 0:0 y 0:0 ; nuiz x 0:0 y 0:0
c REACH psorc <- ng x 0:0 y 0:0 ; nuiz x 0:0 y 0:0
c REACH psordis <- ng x 0:0 y 0:0 ; nuiz x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp, nispdis
      Use(Comgeo)         # static: vol
      integer, intent(in) :: ixs, ixe, iys, iye, ifld, igsp, imirror
      integer, intent(in) :: ingb
      real, intent(in) :: ngbg, cfdiss
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: psorbgg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: psorgc(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: psorc(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: psordis(0:nx+1,0:ny+1,1:nispdis)
      real, intent(inout) :: msor(0:nx+1,0:ny+1,1:nisp)
      integer ix, iy
      do iy = iys, iye
         do ix = ixs, ixe
               psorbgg(ix,iy,igsp) = ngbg*( (0.9 + 0.1*
     .                            (ngbg/ng(ix,iy,igsp))**ingb) ) *
     .                             nuiz(ix,iy,igsp) * vol(ix,iy)
               psorgc(ix,iy,igsp) = -ng(ix,iy,igsp)*nuiz(ix,iy,igsp)*vol(ix,iy) +
     .                              psorbgg(ix,iy,igsp)
               psorc(ix,iy,ifld) = - psorgc(ix,iy,igsp)
               psordis(ix,iy,2) = cfdiss*psorc(ix,iy,1)  # changed below if ishymol=1
               msor(ix,iy,ifld) = 0.
         enddo
      enddo
      if (imirror .eq. 1) then   # inertia gas species is ifld+1
         do iy = iys, iye
            do ix = ixs, ixe
                 psorc(ix,iy,ifld+1)= -psorc(ix,iy,ifld)
                 msor(ix,iy,ifld+1)= 0.
            enddo
         enddo
      endif
      return
      END SUBROUTINE xp_ioniz_h


      SUBROUTINE xp_recomb_h(ixs, ixe, iys, iye, ifld, igsp, imirror, ni,
     .     nurc, psorxrc, psorrgc, msorxr)
c     Hydrogen recombination, ions ifld <-> gas igsp (sides "same"): the
c     ion sink psorxrc = -ni*nurc*vol, the gas source psorrgc = -psorxrc,
c     zero momentum sink; the inertial atoms (imirror = 1, slot ifld+1)
c     take the ions' with the opposite sign. Stored and restored in a local
c     evaluation: psorrgc
c REACH psorxrc <- ni x 0:0 y 0:0 ; nurc x 0:0 y 0:0
c REACH psorrgc <- ni x 0:0 y 0:0 ; nurc x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      Use(Comgeo)         # static: vol
      integer, intent(in) :: ixs, ixe, iys, iye, ifld, igsp, imirror
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: nurc(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: psorxrc(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: psorrgc(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: msorxr(0:nx+1,0:ny+1,1:nisp)
      integer ix, iy
      do iy = iys, iye
         do ix = ixs, ixe
               psorxrc(ix,iy,ifld) = -ni(ix,iy,ifld)*nurc(ix,iy,igsp)*vol(ix,iy)
               psorrgc(ix,iy,igsp) = -psorxrc(ix,iy,ifld)
               msorxr(ix,iy,ifld) = 0.
         enddo
      enddo
      if (imirror .eq. 1) then   # inertia gas species is ifld+1
         do iy = iys, iye
            do ix = ixs, ixe
                 psorxrc(ix,iy,ifld+1)= -psorxrc(ix,iy,ifld)
                 msorxr(ix,iy,ifld+1)= 0.
            enddo
         enddo
      endif
      return
      END SUBROUTINE xp_recomb_h


      SUBROUTINE imp_rate(ismctab, iscx, cfcx, ne, te, tim, izch, nzmax,
     .     zn, kion, krec, kcx)
c     One impurity rate look-up: ismctab 1, imprates (Z only); 2,
c     mcrates, its CX rate scaled by cfcx when iscx = 1; any other value
c     leaves kion, krec, kcx as they are (as today). The table choice is
c     a model switch tested once per look-up, outside any loop here; the
c     look-up dominates the cost (choices.md, T481 C4)
      implicit none
      integer, intent(in) :: ismctab, iscx, izch, nzmax
      integer, intent(in) :: zn
      real, intent(in) :: cfcx, ne, te, tim
      real, intent(inout) :: kion, krec, kcx
      select case (ismctab)
      case (1)
         call imprates(te, izch, nzmax, kion, krec, kcx)
      case (2)
         call mcrates(ne, te, tim, izch, nzmax, zn, kion, krec, kcx)
         if (iscx .eq. 1) kcx = cfcx*kcx  # rescale if desired
      end select
      return
      END SUBROUTINE imp_rate


      SUBROUTINE xp_imp_chain(ixs, ixe, iys, iye, ismctab, iigsp,
     .     imirror, sigvi_floor, cfcximp1, cfcximp2, cfmassfac, fnuizx,
     .     mi, mg, zi, znucl, ne, te, ti, ni, ng, up,
     .     psorbgg, psorg, psor, msor, psorcxg, psorrg, psorxr, msorxr,
     .     psorbgz, nuiz, nuix, nucxi, nucx, nueli, nuelg)
c     The impurity charge-state chain on the source region: per cell and
c     isotope, ionization Z-1 -> Z, recombination and CX Z -> Z-1, with
c     the impurity gas (when present: its ionization, recombination and
c     CX with the hydrogen ions) and the hydrogen gas (psorcxg(,,1), the
c     CX source summed over every isotope and charge state), the
c     background floors (psorbgz, diagnostic) and the momentum sources;
c     the rates nuiz, nuix, nucx, nucxi, nueli, nuelg. Today's per-cell
c     order and summation order (sides "?" in § 4.8: one routine, each
c     side as written). Then the inertial atoms (imirror = isupgon(1) =
c     1, slot iigsp) take ion 1's psor, psorxr with the opposite sign.
c     Stored and restored in a local evaluation: nuiz, nuix, nucx, nucxi,
c     nueli, nuelg, psorxr. Rate constants of the species pairs are user
c     inputs set outside pandf, taken by use (choices.md, T481 C4)
c REACH psor <- ne x 0:0 y 0:0 ; te x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; ni x 0:0 y 0:0 ; ng x 0:0 y 0:0
c REACH psorxr <- ne x 0:0 y 0:0 ; te x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; ni x 0:0 y 0:0 ; ng x 0:0 y 0:0
c REACH psorg <- ne x 0:0 y 0:0 ; te x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; ng x 0:0 y 0:0
c REACH psorrg <- ne x 0:0 y 0:0 ; te x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; ni x 0:0 y 0:0
c REACH psorcxg <- ne x 0:0 y 0:0 ; te x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; ni x 0:0 y 0:0 ; ng x 0:0 y 0:0
c REACH msor <- ne x 0:0 y 0:0 ; te x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; ni x 0:0 y 0:0 ; up x 0:0 y 0:0
c REACH msorxr <- ne x 0:0 y 0:0 ; te x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; ni x 0:0 y 0:0 ; ng x 0:0 y 0:0 ; up x 0:0 y 0:0
c REACH nuix <- ne x 0:0 y 0:0 ; te x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; ni x 0:0 y 0:0 ; ng x 0:0 y 0:0
c REACH nuiz <- ne x 0:0 y 0:0 ; te x 0:0 y 0:0 ; ti x 0:0 y 0:0
c REACH nucx <- ne x 0:0 y 0:0 ; te x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; ni x 0:0 y 0:0
c REACH nucxi <- ne x 0:0 y 0:0 ; te x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; ng x 0:0 y 0:0
c REACH nueli <- ti x 0:0 y 0:0 ; ni x 0:0 y 0:0 ; ng x 0:0 y 0:0
c REACH nuelg <- ti x 0:0 y 0:0 ; ng x 0:0 y 0:0 ; ni x 0:0 y 0:0
c REACH psorbgg <- ne x 0:0 y 0:0 ; te x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; ng x 0:0 y 0:0
c REACH psorbgz <- ne x 0:0 y 0:0 ; te x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; ni x 0:0 y 0:0 ; ng x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp, nhsp, nhgsp, nzsp
      use UEpar, only: nzbackg, ngbackg, inzb, ingb
      use Comtra, only: rcxighg, kelighi, kelighg, keligii, sigcxms
      Use(Comgeo)         # static: vol
      Use(Phyvar)         # static: mp
      integer, intent(in) :: ixs, ixe, iys, iye, ismctab, iigsp, imirror
      real, intent(in) :: sigvi_floor, cfcximp1, cfcximp2, cfmassfac
      real, intent(in) :: fnuizx
      real, intent(in) :: mi(1:nisp), mg(1:ngsp), zi(1:nisp)
      integer, intent(in) :: znucl(1:nisp)    # _integer in bbb.v (review I1-B1)
      real, intent(in) :: ne(0:nx+1,0:ny+1), te(0:nx+1,0:ny+1)
      real, intent(in) :: ti(0:nx+1,0:ny+1)
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: up(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: psorbgg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: psorg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: psor(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: msor(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: psorcxg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: psorrg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: psorxr(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: msorxr(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: psorbgz(0:nx+1,0:ny+1)
      real, intent(inout) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: nuix(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: nucxi(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: nucx(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: nueli(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: nuelg(0:nx+1,0:ny+1,1:ngsp)
      integer ix, iy, ifld, jg, ifld_lcs, jz, ifld_fcs, izch, z1fac
      real nevol, ngvol, krecz, kcxrz, kionz0, kionz, kcxrzig,
     .  niz_floor, pscx0, massfac, kionm, krecm, kcxrm, pxri,
     .  nizm_floor

c     The total source is written as psor+psorxr, where
c     psor = n_(z-1) ne K^i_(z-1) - n_z ne K^i_z     # ionization gain/loss
c     psorxr = -n_z[ne K^r_z+ng K^cx_z]              # cx/r loss from z to z-1
c              +n_(z+1)[ne K^r_(z+1)+ng K^cx_(z+1)]  # cx/r gain to z from z+1
          do iy = iys, iye
             do ix = ixs, ixe

                  nevol = ne(ix,iy) * vol(ix,iy)
                  ngvol = ng(ix,iy,1) * vol(ix,iy)

                  jg = nhgsp
                  ifld_lcs = nhsp
c                 the hydrogen gas's CX source with the impurity ions sums over
c                 every isotope and charge state below: start it here. It was
c                 assigned (=) in the impurity-gas branch, which dropped the
c                 earlier isotopes, and never reset without impurity gas, where
c                 the charge-state loop's -= grew with every RHS call (T476)
                  psorcxg(ix,iy,1) = 0.
                  do jz = 1, size(nzsp)         # for all impurity isotopes
                     if (nzsp(jz)==0) break
                     ifld_fcs = ifld_lcs + 1
                     ifld_lcs = ifld_fcs + nzsp(jz) - 1
                     if (ngsp .gt. nhgsp) then  # impurity gas is present
                         jg = jg + 1
                         call imp_rate(ismctab, 0, 1., ne(ix,iy),
     .                         te(ix,iy), ti(ix,iy)*mp/mi(1), 0,
     .                         nzsp(jz), znucl(ifld_fcs), kionz0, krecz,
     .                         kcxrz)  # rates for Z=0 gas
                         kionz0 = kionz0 + sigvi_floor
			 psorbgg(ix,iy,jg)= ngbackg(jg)*
     .                     (0.9+0.1*(ngbackg(jg)/ng(ix,iy,jg))**ingb) *
     .                                                      nevol*kionz0
                         psorg(ix,iy,jg) = -ng(ix,iy,jg)*nevol*kionz0 +
     .                                      psorbgg(ix,iy,jg)
                         psor(ix,iy,ifld_fcs) = - psorg(ix,iy,jg)
                         msor(ix,iy,ifld_fcs)= 0.  # zero gas mom. assumed
                         call imp_rate(ismctab, 1, cfcximp1, ne(ix,iy),
     .                         te(ix,iy), ti(ix,iy)*mp/mi(1), 1,
     .                         nzsp(jz), znucl(ifld_fcs), kionz, krecz,
     .                         kcxrz)  # rates for Z=1 ions
                         kionz = kionz + sigvi_floor # only to set kionm below
                         kcxrzig = rcxighg(jg)*kcxrz  # K_cx of ng(jg)+ni(1)->
                         niz_floor = nzbackg(ifld_fcs) * (0.9 + 0.1*
     .                          (nzbackg(ifld_fcs)/ni(ix,iy,ifld_fcs))**inzb)
                         pscx0 = ngvol*(ni(ix,iy,ifld_fcs)-niz_floor)*kcxrz -
     .                           ng(ix,iy,jg)*ni(ix,iy,1)*vol(ix,iy)*
     .                                                        kcxrzig
                         psorcxg(ix,iy,jg) = pscx0
                         psorcxg(ix,iy,1) = psorcxg(ix,iy,1) - pscx0
                         psorrg(ix,iy,jg) = nevol*(ni(ix,iy,ifld_fcs)-
     .                                                   niz_floor)*krecz
                         psorxr(ix,iy,ifld_fcs)= -psorrg(ix,iy,jg) - pscx0
                         psorxr(ix,iy,1) = psorxr(ix,iy,1) + pscx0
cc                    Note: summed over ion/neutrals here backgrd source=0
                         massfac = cfmassfac*16*mi(1)/(3*(mg(jg)+mi(1)))
                         nuiz(ix,iy,jg) = kionz0*ne(ix,iy)
                         nuix(ix,iy,jg) = fnuizx*nuiz(ix,iy,jg) +
     .                                   kcxrzig*ni(ix,iy,1) +
     .                         massfac*( kelighi(jg)*ni(ix,iy,1) +
     .                                   kelighg(jg)*ng(ix,iy,1) )
                         nucxi(ix,iy,ifld_fcs) = sigcxms(ifld_fcs,jg)*
     .                          sqrt(ti(ix,iy)/mi(ifld_fcs))*ng(ix,iy,jg)
                         nucx(ix,iy,jg) = sigcxms(ifld_fcs,jg)*
     .                        sqrt(ti(ix,iy)/mi(ifld_fcs))*ni(ix,iy,ifld_fcs)
                         massfac = cfmassfac*16*mi(ifld_fcs)/
     .                                               (3*(mg(jg)+mi(ifld_fcs)))
                         nueli(ix,iy,ifld_fcs) = massfac*( keligii(jg)*
     .                                                    ng(ix,iy,jg) )
                         nuelg(ix,iy,jg) = massfac*( keligii(jg)*
     .                                                    ni(ix,iy,ifld_fcs) )

                     else                       # no impurity gas present
                         izch = nint(zi(ifld_fcs))
                         call imp_rate(ismctab, 0, 1., ne(ix,iy),
     .                         te(ix,iy), ti(ix,iy)*mp/mi(1), izch,
     .                         nzsp(jz), znucl(ifld_fcs), kionz, krecz,
     .                         kcxrz)
                         kionz = kionz + sigvi_floor
                         psor(ix,iy,ifld_fcs) = 0.   # in case nzspt=1
                         psorxr(ix,iy,ifld_fcs) = 0.
                         msor(ix,iy,ifld_fcs) = 0.   # in case nzspt=1
                         msorxr(ix,iy,ifld_fcs) = 0.
                         krecz = 0.
                         kcxrz = 0.
                     endif   # end if-branches for Z=1 with/wo impurity gas
                     if (znucl(ifld_fcs)==1) then
                         # hydrogenic impurity: include cx on ifld_fcs in nuix
                         nuix(ix,iy,jg) = nuix(ix,iy,jg) +
     .                                   kcxrz*ni(ix,iy,ifld_fcs)
                         nuix(ix,iy,1) = nuix(ix,iy,1) +
     .                                   kcxrzig*ni(ix,iy,ifld_fcs)
                     endif

                     kionm = kionz     # set values as previous charge state
                     krecm = krecz
                     kcxrm = kcxrz

                     do ifld = ifld_fcs + 1, ifld_lcs  # for charge states Z > 1
                        izch = nint(zi(ifld))
                        call imp_rate(ismctab, 1, cfcximp2, ne(ix,iy),
     .                        te(ix,iy), ti(ix,iy)*mp/mi(1), izch,
     .                        nzsp(jz), znucl(ifld), kionz, krecz, kcxrz)
                        kionz = kionz + sigvi_floor
			if (ifld==ifld_lcs) kionz = 0. #ensure no lcs ioniz
                        pxri = 0.    # gets reset if ifld.eq.ifld_fcs+1
                        z1fac = 1.   # gets reset = 0 if ifld.eq.ifld_fcs+1

                        if (ifld .eq. ifld_fcs+1) then #for 2nd charge-state
                           nizm_floor = nzbackg(ifld_fcs) * (0.9 + 0.1*
     .                         (nzbackg(ifld_fcs)/ni(ix,iy,ifld_fcs))**inzb)
                           psor(ix,iy,ifld_fcs) = psor(ix,iy,ifld_fcs)-
     .                            nevol*(ni(ix,iy,ifld_fcs)-nizm_floor)*
     .                                                            kionm
c                          the floor is a source of nuclei: + (T476)
			   psorbgz(ix,iy) = psorbgz(ix,iy)+nevol*nizm_floor*
     .                                                            kionm
	                   msor(ix,iy,ifld_fcs) = msor(ix,iy,ifld_fcs)-
     .                            nevol*(ni(ix,iy,ifld_fcs))*
     .                            kionm*mi(ifld_fcs)*up(ix,iy,ifld_fcs)
                           pxri = psorxr(ix,iy,ifld_fcs) #set in Z=1 loop
                           z1fac = 0.
                        endif

                        niz_floor = nzbackg(ifld) * (0.9 + 0.1*
     .                            (nzbackg(ifld)/ni(ix,iy,ifld))**inzb)
                        psor(ix,iy,ifld) = nevol *
     .                                     ( ni(ix,iy,ifld-1) * kionm -
     .                             (ni(ix,iy,ifld)-niz_floor) * kionz )
			psorbgz(ix,iy) = psorbgz(ix,iy)+nevol*niz_floor*kionz
                        msor(ix,iy,ifld) = nevol *
     .                                  ( ni(ix,iy,ifld-1) * kionm *
     .                                   mi(ifld-1) * up(ix,iy,ifld-1) -
     .                            (ni(ix,iy,ifld)) * kionz *
     .                                     mi(ifld) * up(ix,iy,ifld) )
                        psorxr(ix,iy,ifld-1) = pxri-z1fac*(nevol*krecm +
     .                                                     ngvol*kcxrm) *
     .                                    (ni(ix,iy,ifld-1)-nizm_floor) +
     .                                   (nevol*krecz + ngvol*kcxrz) *
     .                                                   ni(ix,iy,ifld)
			psorbgz(ix,iy) = psorbgz(ix,iy) + z1fac*
     .                                   (nevol*krecm + ngvol*kcxrm) *
     .                                   nizm_floor
                        msorxr(ix,iy,ifld-1) = 0. - (nevol*krecm +
     .                                               ngvol*kcxrm) *
     .                                    (ni(ix,iy,ifld-1)) *
     .                                      mi(ifld-1)*up(ix,iy,ifld-1) +
     .                        (nevol*krecz + ngvol*kcxrz)*ni(ix,iy,ifld)*
     .                                            mi(ifld)*up(ix,iy,ifld)
                        psorxr(ix,iy,1) = psorxr(ix,iy,1) + ngvol*
     .                                               ni(ix,iy,ifld)*kcxrz
                        psorcxg(ix,iy,1) = psorcxg(ix,iy,1) - ngvol*
     .                                               ni(ix,iy,ifld)*kcxrz
                        nucxi(ix,iy,ifld) = sigcxms(ifld,jg)*
     .                              sqrt(ti(ix,iy)/mi(ifld))*ng(ix,iy,jg)
                        nucx(ix,iy,jg) = nucx(ix,iy,jg) + sigcxms(ifld,jg)*
     .                          sqrt(ti(ix,iy)/mi(ifld))*ni(ix,iy,ifld)
                        massfac = cfmassfac*16*mi(ifld)/
     .                                              (3*(mg(jg)+mi(ifld)))
                        nueli(ix,iy,ifld) = massfac*( keligii(jg)*
     .                                                   ng(ix,iy,jg) )
                        nuelg(ix,iy,jg) = nuelg(ix,iy,jg) + massfac*
     .                                  ( keligii(jg)*ni(ix,iy,ifld) )

                        kionm = kionz
                        krecm = krecz
                        kcxrm = kcxrz
                        nizm_floor = niz_floor
                        if (ifld .eq. ifld_lcs) then  # last charge-state
                          psorxr(ix,iy,ifld) = -(nevol * krecz +
     .                                           ngvol * kcxrz) *
     .                                          (ni(ix,iy,ifld)-niz_floor)
			  psorbgz(ix,iy) = psorbgz(ix,iy) + niz_floor *
     .                                      (nevol*krecz + ngvol*kcxrz)
                          msorxr(ix,iy,ifld) = -(nevol * krecz +
     .                                           ngvol * kcxrz) *
     .                                          (ni(ix,iy,ifld))*
     .                                             mi(ifld)*up(ix,iy,ifld)
                          nuix(ix,iy,jg) = nuix(ix,iy,jg) + nucx(ix,iy,jg) +
     .                                     nuelg(ix,iy,jg)
                        endif


                     enddo   # end do-loop on charge states for isotope jz
                  enddo  # end do-loop on impurity isotopes
            end do
           end do
c
c   neutral particle source/sink for isupgon=1; make consistent with impurity
c   contributions just calculated for multispecies
      if (imirror .eq. 1) then #should be generalized to D & T
         do iy = iys, iye
            do ix = ixs, ixe
                 psor(ix,iy,iigsp)= -psor(ix,iy,1)
                 psorxr(ix,iy,iigsp)= -psorxr(ix,iy,1)
            enddo
         enddo
      endif
      return
      END SUBROUTINE xp_imp_chain


      SUBROUTINE xp_h2_dissoc(ixs, ixe, iys, iye, ishymol, ismolcrm,
     .     iigsp, imirror, ingb, ngbg2, cfcrma, cfcrmi, ne, te, ng, nuiz,
     .     psorbgg, psorgc, psorg, psordisg, psordis, psor)
c     Hydrogen molecules (gas 2): the molecule sink psorgc(,,2) with its
c     background floor (no averaging: psorg(,,2) = psorgc(,,2)), the
c     dissociation products psordisg, psordis to the ions (psor(,,1)) and,
c     with inertial atoms (imirror = isupgon(1) = 1), to slot iigsp
c     (sides "?" in § 4.8: each side as written today). Stored and
c     restored in a local evaluation: psorgc, psordis
c REACH psorbgg <- ng x 0:0 y 0:0 ; nuiz x 0:0 y 0:0
c REACH psorgc <- ng x 0:0 y 0:0 ; nuiz x 0:0 y 0:0
c REACH psorg <- ng x 0:0 y 0:0 ; nuiz x 0:0 y 0:0
c REACH psordisg <- ng x 0:0 y 0:0 ; nuiz x 0:0 y 0:0 ; ne x 0:0 y 0:0 ; te x 0:0 y 0:0
c REACH psordis <- ng x 0:0 y 0:0 ; nuiz x 0:0 y 0:0 ; ne x 0:0 y 0:0 ; te x 0:0 y 0:0
c REACH psor <- ng x 0:0 y 0:0 ; nuiz x 0:0 y 0:0 ; ne x 0:0 y 0:0 ; te x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp, nispdis
      Use(Comgeo)         # static: vol
      integer, intent(in) :: ixs, ixe, iys, iye, ishymol
      integer, intent(in) :: iigsp, imirror, ingb
      real, intent(in) :: ismolcrm, ngbg2, cfcrma, cfcrmi
      real, intent(in) :: ne(0:nx+1,0:ny+1), te(0:nx+1,0:ny+1)
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: psorbgg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: psorgc(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: psorg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: psordisg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: psordis(0:nx+1,0:ny+1,1:nispdis)
      real, intent(inout) :: psor(0:nx+1,0:ny+1,1:nisp)
      integer ix, iy
      real sv_crumpet
      external sv_crumpet
        do iy = iys, iye
         do ix = ixs, ixe
           psorbgg(ix,iy,2) = ngbg2*
     .                     (0.9+0.1*(ngbg2/ng(ix,iy,2))**ingb ) *
     .                                        nuiz(ix,iy,2) * vol(ix,iy)
           psorgc(ix,iy,2) = - ng(ix,iy,2)*nuiz(ix,iy,2)*vol(ix,iy) +
     .                        psorbgg(ix,iy,2)
                psorg(ix,iy,2) = psorgc(ix,iy,2)  # no mol sor averaging
                psordisg(ix,iy,2) = -ng(ix,iy,2)*nuiz(ix,iy,2)*vol(ix,iy)
                psordis(ix,iy,2) =
     .                  - (1-ishymol*ismolcrm)*2*psordisg(ix,iy,2)
     .                  + ishymol*ismolcrm*cfcrma*ng(ix,iy,2)*vol(ix,iy)
     .                  * sv_crumpet(te(ix,iy),ne(ix,iy),11)
                # 2 atoms per molecule in old model, rates from CRM for new
                psordisg(ix,iy,1)=psordis(ix,iy,2)
                psordis(ix,iy,1) = -cfcrmi*(2*psordisg(ix,iy,2)+
     .                              psordis(ix,iy,2))
                psor(ix,iy,1) = psor(ix,iy,1) + psordis(ix,iy,1)
         enddo
        enddo
c ... TODO: How to deal with diffusive atom model - is it maintained?
      if (imirror .eq. 1) then
        do iy = iys, iye
         do ix = ixs, ixe
                  psor(ix,iy,iigsp) = psor(ix,iy,iigsp) + psordis(ix,iy,iigsp)
         enddo
        enddo
      endif
      return
      END SUBROUTINE xp_h2_dissoc
