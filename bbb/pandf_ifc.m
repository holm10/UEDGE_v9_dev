c!include "bbb.h"
c!include "../com/com.h"
c!include "../mppl.h"
c!include "../sptodp.h"

c-----------------------------------------------------------------------
c     The interface layer of the pandf tree (YOLO T481; design: tracker
c     docs/T455-create-a-yolo-branch/yolo/context/interface-layer.md).
c
c     pandf_stage runs one stage of the right-hand side. The serial
c     pandf (bbb/pandf.m) and the parallel drivers OMPPandf and
c     OMPPandf_XPT (ppp/omp_parallel.F90) call the same stage numbers,
c     each in its own order and range nesting (§ 5.4): the loop ranges
c     are still the Selec scalars that initialize_ranges or
c     OMPinitialize_ranges2D set before the call.
c
c     Stage list (today's routines):
c        0  chunk init: zero psorcxg, psorrg, psordis    (parallel only)
c        1  convsr_vo1        2  convsr_vo2
c        3  convsr_aux1       4  convsr_aux2
c        5  calc_plasma_diffusivities
c        6  initialize_driftterms
c        7  calc_driftterms1  8  calc_driftterms2
c        9  calc_currents     (isphion+isphiofft = 1)
c       10  calc_fqp1        11  calc_fqp2  (isphion+isphiofft = 1)
c       12  calc_friction    13  calc_elec_velocities
c       14  calc_volumetric_sources
c       15  gas transport: neudif, neudifpg, neudifl or neudifo by
c           ineudif (serial); neudifpg (parallel: exmain and
c           OMPPandf1Rhs refuse ineudif /= 2 there)
c       16  calc_srcmod
c       17  calc_plasma_viscosities
c       18  calc_plasma_heatconductivities
c       19  calc_plasma_equipartition
c       20  calc_gas_heatconductivities
c       21  engbalg          22  calc_plasma_transport
c       23  calc_fniycbo
c       24  scale_mcnsor     (ismcnon /= 0; serial only)
c       25  calc_plasma_momentum_coeffs
c       26  calc_plasma_momentum
c       27  upvisneo         (cfvisxneov+cfvisxneoq > 0; serial only)
c       28  calc_plasma_energy
c       29  calc_gas_energy  30  calc_feeiycbo
c       31  calc_plasma_particle_residuals
c       32  calc_gas_continuity_residuals
c       33  calc_plasma_momentum_residuals
c       34  calc_gas_energy_residuals
c       35  calc_atom_seic
c       36  calc_plasma_energy_residuals
c       37  calc_potential_residuals (isphion = 1)
c       38  calc_rhs         39  bouncon
c     Serial only (24, 27, and 15's ineudif /= 2 forms): the parallel
c     drivers do not call them, and exmain refuses the inputs that need
c     them with the parallel RHS (bbb/odesetup.m, T70).
c     ipardrv = 1 marks a call from a parallel driver: a stage then does no
c     timing into the shared Timing group.
c-----------------------------------------------------------------------
      subroutine pandf_stage(istage, ipardrv, xc, yc, neq, yl, yldot)
      implicit none
      integer istage, ipardrv, xc, yc, neq
      real yl(*), yldot(*)
      Use(UEpar)          # isphion, isphiofft, ineudif
      Use(MCN_sources)    # ismcnon
      Use(Coefeq)         # cfvisxneov, cfvisxneoq
      Use(Timing)         # istimingon, ttnpg
      Use(Rhsides)        # psorcxg, psorrg, psordis
      real tick, tock, tsnpg
      external tick, tock

      select case (istage)
      case (0)
         psorcxg = 0
         psorrg = 0
         psordis = 0
      case (1)
         call convsr_vo1 (xc, yc, yl)
      case (2)
         call convsr_vo2 (xc, yc, yl)
      case (3)
         call convsr_aux1 (xc, yc)
      case (4)
         call convsr_aux2 (xc, yc)
      case (5)
         call calc_plasma_diffusivities
      case (6)
         call initialize_driftterms
      case (7)
         call calc_driftterms1
      case (8)
         call calc_driftterms2
      case (9)
         if (isphion+isphiofft .eq. 1) call calc_currents
      case (10)
         if (isphion+isphiofft .eq. 1) call calc_fqp1
      case (11)
         if (isphion+isphiofft .eq. 1) call calc_fqp2
      case (12)
         call calc_friction(xc)
      case (13)
         call calc_elec_velocities
      case (14)
         call calc_volumetric_sources(xc, yc)
      case (15)
         if (ipardrv .eq. 1) then
            call neudifpg
         elseif (ineudif .eq. 1) then
            call neudif
         elseif (ineudif .eq. 2) then
            if (istimingon .eq. 1) tsnpg = tick()
            call neudifpg
            if (istimingon .eq. 1) call acctim(ttnpg, tock(tsnpg))
         elseif (ineudif .eq. 3) then
            call neudifl
         else
            call neudifo
         endif
      case (16)
         call calc_srcmod
      case (17)
         call calc_plasma_viscosities
      case (18)
         call calc_plasma_heatconductivities
      case (19)
         call calc_plasma_equipartition
      case (20)
         call calc_gas_heatconductivities
      case (21)
         call engbalg
      case (22)
         call calc_plasma_transport
      case (23)
         call calc_fniycbo
      case (24)
         if (ismcnon .ne. 0) call scale_mcnsor
      case (25)
         call calc_plasma_momentum_coeffs
      case (26)
         call calc_plasma_momentum(xc, yc)
      case (27)
         if (cfvisxneov+cfvisxneoq > 0.) call upvisneo
      case (28)
         call calc_plasma_energy(xc, yc)
      case (29)
         call calc_gas_energy
      case (30)
         call calc_feeiycbo
      case (31)
         call calc_plasma_particle_residuals
      case (32)
         call calc_gas_continuity_residuals
      case (33)
         call calc_plasma_momentum_residuals
      case (34)
         call calc_gas_energy_residuals
      case (35)
         call calc_atom_seic
      case (36)
         call calc_plasma_energy_residuals(xc, yc)
      case (37)
         if (isphion .eq. 1) call calc_potential_residuals
      case (38)
         call calc_rhs(yldot)
      case (39)
         call bouncon(neq, yldot)
      end select
      return
      end subroutine pandf_stage

c-----------------------------------------------------------------------
c     Helpers of the interface layer (T481 C2; interface-layer.md § 3.3,
c     § 3.5). Each step uses one only where the result stays bitwise
c     (div_ucell: up_asm_div since T482 M7; a shared divergence everywhere
c     is step B8).
c-----------------------------------------------------------------------
      subroutine div_cell(ixs, ixe, iys, iye, fluxfacy, fx, fy, res)
c     res -= (fx(ix)-fx(ixm1)) + fluxfacy*(fy(iy)-fy(iy-1)) on the cells
c     of the range: the divergence of a cell's face fluxes
c REACH res <- fx x -1:0 y 0:0 ; fy x 0:0 y -1:0
      implicit none
      use Dim, only: nx, ny
      use Selec, only: ixm1
      integer, intent(in) :: ixs, ixe, iys, iye
      real, intent(in) :: fluxfacy
      real, intent(in) :: fx(0:nx+1,0:ny+1), fy(0:nx+1,0:ny+1)
      real, intent(inout) :: res(0:nx+1,0:ny+1)
      integer ix, iy, ix1
      do iy = iys, iye
         do ix = ixs, ixe
            ix1 = ixm1(ix,iy)
            res(ix,iy) = res(ix,iy) - ( (fx(ix,iy) - fx(ix1,iy))
     .                       + fluxfacy*(fy(ix,iy) - fy(ix,iy-1)) )
         enddo
      enddo
      return
      end subroutine div_cell

      subroutine div_ucell(ixs, ixe, iys, iye, fluxfacy, fx, fy, res)
c     The staggered momentum cell between cells ix and ixp1(ix,iy): the
c     x-fluxes sit at cell centres, so res -= (fx(ixp1)-fx(ix)) +
c     fluxfacy*(fy(iy)-fy(iy-1))
c REACH res <- fx x 0:+1 y 0:0 ; fy x 0:0 y -1:0
      implicit none
      use Dim, only: nx, ny
      use Selec, only: ixp1
      integer, intent(in) :: ixs, ixe, iys, iye
      real, intent(in) :: fluxfacy
      real, intent(in) :: fx(0:nx+1,0:ny+1), fy(0:nx+1,0:ny+1)
      real, intent(inout) :: res(0:nx+1,0:ny+1)
      integer ix, iy, ix2
      do iy = iys, iye
         do ix = ixs, ixe
            ix2 = ixp1(ix,iy)
            res(ix,iy) = res(ix,iy) - ( (fx(ix2,iy) - fx(ix,iy))
     .                       + fluxfacy*(fy(ix,iy) - fy(ix,iy-1)) )
         enddo
      enddo
      return
      end subroutine div_ucell

      real function yint_lin(a, ix, iy, k)
c     The y-face value of a on face (ix,iy) seen from side k (0: cell iy,
c     1: cell iy+1), the 5-point non-orthogonal interpolation of
c     convsr_aux2 (interpte, interpphi: Noggeo's fxm, fx0, fxp, fxmy, fxpy)
c REACH yint_lin <- a x -1:+1 y 0:+1
      implicit none
      use Dim, only: nx, ny
      use Selec, only: ixm1, ixp1
      Use(Noggeo)         # static: fxm, fx0, fxp, fxmy, fxpy
      integer, intent(in) :: ix, iy, k
      real, intent(in) :: a(0:nx+1,0:ny+1)
      yint_lin = fxm (ix,iy,k)*a(ixm1(ix,iy+k)  ,iy+k  ) +
     .           fx0 (ix,iy,k)*a(ix             ,iy+k  ) +
     .           fxp (ix,iy,k)*a(ixp1(ix,iy+k)  ,iy+k  ) +
     .           fxmy(ix,iy,k)*a(ixm1(ix,iy+1-k),iy+1-k) +
     .           fxpy(ix,iy,k)*a(ixp1(ix,iy+1-k),iy+1-k)
      return
      end function yint_lin

      real function yint_log(a, ix, iy, k)
c     As yint_lin on log(a), then exp (interpni, interpng)
c REACH yint_log <- a x -1:+1 y 0:+1
      implicit none
      use Dim, only: nx, ny
      use Selec, only: ixm1, ixp1
      Use(Noggeo)         # static: fxm, fx0, fxp, fxmy, fxpy
      integer, intent(in) :: ix, iy, k
      real, intent(in) :: a(0:nx+1,0:ny+1)
      yint_log = exp (
     .           fxm (ix,iy,k)*log(a(ixm1(ix,iy+k)  ,iy+k  )) +
     .           fx0 (ix,iy,k)*log(a(ix             ,iy+k  )) +
     .           fxp (ix,iy,k)*log(a(ixp1(ix,iy+k)  ,iy+k  )) +
     .           fxmy(ix,iy,k)*log(a(ixm1(ix,iy+1-k),iy+1-k)) +
     .           fxpy(ix,iy,k)*log(a(ixp1(ix,iy+1-k),iy+1-k)) )
      return
      end function yint_log

      real function co_up_centre(upc, upm)
c     The cell-centre parallel velocity of a species in cell (ix,iy) from
c     its two x-face values, upc = up(ix,iy,k) and upm = up(ixm1(ix,iy),
c     iy,k): the plain average 0.5*(upc+upm) in today's operand order
c     (T482 M8; design section 9.3 (a): T486's single switch point for a
c     co-located velocity). The caller picks the two faces (reach up x
c     -1:0 y 0:0). Scalars, not the up array: up is a Forthon pointer, and
c     passing it to an explicit-shape dummy once per cell packed it
c     (_gfortran_internal_pack) at every call, about 1.5 % of the
c     instructions of input_example's serial Jacobian (T482 timing)
      implicit none
      real, intent(in) :: upc, upm
      co_up_centre = 0.5*(upc+upm)
      return
      end function co_up_centre

      subroutine sp_lists(nsp, zi, nion, iion, nneu, ineu)
c     Species lists for the dispatch (§ 3.4): charged species (zi > 0)
c     and inertial atoms (zi = 0), each in ascending species order
      implicit none
      integer, intent(in) :: nsp
      real, intent(in) :: zi(nsp)
      integer, intent(out) :: nion, iion(nsp), nneu, ineu(nsp)
      integer ifld
      nion = 0
      nneu = 0
      do ifld = 1, nsp
         if (zi(ifld) .gt. 0.) then
            nion = nion + 1
            iion(nion) = ifld
         else
            nneu = nneu + 1
            ineu(nneu) = ifld
         endif
      enddo
      return
      end subroutine sp_lists

      subroutine rng_runs(ixs, ixe, iys, iye, isel, ival, nrun, irun)
c     Range helper: the runs of contiguous ix with isel(ix,iy) = ival in
c     each row of the range, as (iy, ix first, ix last), rows ascending.
c     Lets a rectangular kernel run on a face or cell list built from a
c     per-cell selector (§ 3.4) without a test in its loop
      implicit none
      use Dim, only: nx, ny
      integer, intent(in) :: ixs, ixe, iys, iye
      integer, intent(in) :: isel(0:nx+1,0:ny+1), ival
      integer, intent(out) :: nrun, irun(3,*)
      integer ix, iy
      logical inrun
      nrun = 0
      do iy = iys, iye
         inrun = .false.
         do ix = ixs, ixe
            if (isel(ix,iy) .eq. ival) then
               if (.not. inrun) then
                  nrun = nrun + 1
                  irun(1,nrun) = iy
                  irun(2,nrun) = ix
                  inrun = .true.
               endif
               irun(3,nrun) = ix
            else
               inrun = .false.
            endif
         enddo
      enddo
      return
      end subroutine rng_runs

      subroutine rng_rect(ixs, ixe, iys, iye, nrun, irun)
c     Range helper: the rectangle ixs:ixe x iys:iye as a run list, one
c     run per row, rows ascending (the form rng_runs returns)
      implicit none
      integer, intent(in) :: ixs, ixe, iys, iye
      integer, intent(out) :: nrun, irun(3,*)
      integer iy
      nrun = 0
      if (ixe .lt. ixs) return
      do iy = iys, iye
         nrun = nrun + 1
         irun(1,nrun) = iy
         irun(2,nrun) = ixs
         irun(3,nrun) = ixe
      enddo
      return
      end subroutine rng_rect
