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

