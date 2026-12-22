c!include "bbb.h"
c!include "../com/com.h"
c!include "../mppl.h"
c!include "../sptodp.h"


      SUBROUTINE initialize_ismcnon(ylneq)
      IMPLICIT NONE
      integer ifld
      real ylneq
      Use(MCN_dim)
      Use(MCN_sources)
      Use(UEpar)
      Use(Comflo)
      Use(Comtra)
      Use(Compla)
      Use(Coefeq)
      Use(PNC_params)
      Use(Time_dep_nwt)
      Use(Ext_neutrals)
      Use(Dim)
      

c     Set switches for neutrals-related source terms in plasma equations
c     (MER 1996/10/28)
c     (IJ  2015/04/06) add ismcnon>=3 for external call to run_neutrals 
      if (ismcnon .eq. 1) then        # use MC sources only:
         if (svrpkg .eq. "cvode") then
           call xerrab('*** ismcnon=1 not allowed for cvode ***')
         endif
         cfneut=0.
         if (isupgon(1) .eq. 1) then
            cfvgpx(iigsp)=0.
            cfvgpy(iigsp)=0.
            cfvcsx(iigsp)=0.
            cfvcsy(iigsp)=0.
         endif
         cmneut=1.
      else if (ismcnon .eq. 2) then    # switch between two models:
         if (ylneq .gt. 0) then   # use fluid model for Jacobian
            cfneut=1.
            if (isupgon(1) .eq. 1) then
               cfvgpx(iigsp)=1.
               cfvgpy(iigsp)=1.
               cfvcsx(iigsp)=1.
               cfvcsy(iigsp)=1.
            endif
            cmneut=0.
         elseif (ylneq .lt. 0) then     # use MC model for evaluation
            cfneut=0.
            if (isupgon(1) .eq. 1) then
               cfvgpx(iigsp)=0.
               cfvgpy(iigsp)=0.
               cfvcsx(iigsp)=0.
               cfvcsy(iigsp)=0.
            endif
            cmneut=1.
         else
            call xerrab('*** PANDF: ismcnon=2 & yl(neq+1)=0 ???')
         endif
      else if (ismcnon .eq. 3) then         # switch between two neutral models internally
         if (ylneq .gt. 0) then         # use fluid model for preconditioner
            if (extneutmeth .eq. 1) then				#fluid source & implicit MC flux
               cfneut=1.     #turn on  fluid sources
               cfneutdiv=0.  #turn off fluid div fluxes  
               cmneut=0.     #turn off MC sources
               cmneutdiv=1.  #turn on  MC div fluxes    
               if (isupgon(1) .eq. 1) then
                  cfvgpx(iigsp)=1.
                  cfvgpy(iigsp)=1.
                  cfvcsx(iigsp)=1.
                  cfvcsy(iigsp)=1.
               endif         
            else         								#fluid source & fluid flux
               cfneut=1.     #turn on fluid sources
               cfneutdiv=1.  #turn on fluid div fluxes  
               cmneut=0.     #turn off MC sources
               cmneutdiv=0.  #turn off MC div fluxes    
               if (isupgon(1) .eq. 1) then
                  cfvgpx(iigsp)=1.
                  cfvgpy(iigsp)=1.
                  cfvcsx(iigsp)=1.
                  cfvcsy(iigsp)=1.
               endif
            endif 
         elseif (ylneq .lt. 0) then     # use MC model for RHS evaluation
            if (extneutmeth .eq. 1) then				#fluid source & implicit MC flux
               cfneut=1.     #turn on  fluid sources
               cfneutdiv=0.  #turn off fluid div fluxes  
               cmneut=0.     #turn off MC sources
               cmneutdiv=1.  #turn on  MC div fluxes             
               if (isupgon(1) .eq. 1) then
                  cfvgpx(iigsp)=1.
                  cfvgpy(iigsp)=1.
                  cfvcsx(iigsp)=1.
                  cfvcsy(iigsp)=1.
               endif
            else         								#MC source & fluid flux
               cfneut=0.     #turn off fluid sources
               cfneutdiv=1.  #turn on  fluid div fluxes  
               cmneut=1.     #turn on  MC sources
               cmneutdiv=0.  #turn off MC div fluxes    
               if (isupgon(1) .eq. 1) then
                  cfvgpx(iigsp)=0.
                  cfvgpy(iigsp)=0.
                  cfvcsx(iigsp)=0.
                  cfvcsy(iigsp)=0.
               endif
            endif 

         else
            call xerrab('*** PANDF: ismcnon=3 & yl(neq+1)=0 ???')
         endif
         if (ylneq .lt. 0) then       # RHS eval (not precon eval)
			if (isextneuton .ne. 0) then  # implicit use of external neutrals inside exmain
                #Neutral step
                dtold=dtreal
                dtreal=dtneut
                call store_neutrals
                call run_neutrals		  # extneutopt sets choice of model
                call update_neutrals
                dtreal=dtold
            endif
        endif
      else if (ismcnon .eq. 4) then # test a different fluid model in the preconditioner
         if (ylneq .gt. 0) then   # Precon eval
            parvis=parvis*pnc_cfparvis
            travis=travis*pnc_cftravis
            do ifld=1,nisp
              ni(:,:,ifld)=ni(:,:,ifld)*pnc_cfni(ifld)
              up(:,:,ifld)=up(:,:,ifld)*pnc_cfup(ifld)
            enddo
c            write(*,*) 'ismcnon=4'
c            write(*,*) parvis
         endif
      end if #ismcnon


      END SUBROUTINE initialize_ismcnon



      SUBROUTINE calc_volumetric_sources(xc, yc)
c     Stage 14 (T481 C4): the volumetric particle sources and the rates,
c     by the terms below in today's order. The source region is ixs1:ixf6
c     x iys1:iyf6 (initialize_ranges: the perturbed cell alone in a local
c     evaluation, interface-layer.md § 2.3 H1): rates and sources outside
c     it keep the values of the last full evaluation. In a local evaluation
c     jacobian_store_volsources stores, and jacobian_reset restores, the
c     perturbed cell's nuiz, nurc, nucx, nuix, nuelg, nucxi, nueli, psorc,
c     psorxr, psordis, psorgc, psorrgc and psorcxgc (bbb/pandf_jacobian.m).
c     This stage owns the source accumulators and zeroes them on the whole
c     array (§ 2.3 H3, H4).
c STAGE 14 OUT nuiz,nurc,nucx,nuix,nucxi,nueli,nuelg,rtau,rtaux,rtauy,psor,psorxr,psorg,psorrg,psorcxg,psordis,psordisg,psorc,psorxrc,psorgc,psorrgc,psorbgg,psorbgz,msor,msorxr,nuvl IN ni,ng,te,ti,ne,up
c     (also zeroed here: snic, sniv, psori, smoc, smov, seec, seev, seic,
c     seiv, seik, seid, seidh; and calc_curr_cx's outputs when cfqyn > 0)
      IMPLICIT NONE
      Use(Selec)
      Use(Dim)
      Use(Rhsides)
      Use(Share)
      Use(Compla)
      Use(Comgeo)
      Use(Conduc)
      Use(Fixsrc)
      Use(UEpar)
      Use(Coefeq)
      Use(Comtra)
      Use(Phyvar)
      Use(Imprad)
      Use(Timing)
      Use(Xpoint_indices)
      Use(PandfTiming)
      Use(Lsode)
      Use(Bcond)
      Use(Gradients)
      Use(Cfric)
      Use(Comflo)
      Use(Jacobian_restore)
      Use(ParallelEval)
      integer xc, yc
      integer ifld, igsp, j2pwr, j5pwr, i2pwr, i5pwr
      real ne_sgvi, tsimp
      real tick
      external tick
************************************************************************
*   We Calculate the source terms now.
************************************************************************
*  ---------------------------------------------------------------------
*  Coefficients for the source terms.
*  ---------------------------------------------------------------------

       snic = 0.0
       sniv = 0.0
       psori = 0.0
       smoc = 0.0
       smov = 0.0
       seec = 0.0
       seev = 0.0
       seic = 0.0
       seiv = 0.0
       seik = 0.0
       seid = 0.0
       seidh = 0.0
       psorbgz = 0.    # diagnostic only

c ... Effective Lyman-alpha optical depth factors used if istabon=14 or
c ... 15 for hydr. rate look-ups; rtauxfac<=0 bypasses them
      if (rtauxfac .gt. 0.) call co_rtau(rtauxfac, rtauyfac, rt_scal,
     .                                   ng, rtaux, rtauy, rtau)

*  -- recalculate particle source psor if ifixpsor=0 --
c...  The particle source can be frozen if ifixpsor.ne.0
      if(ifixpsor .eq. 0) then

c ...   Hydrogen ions (zi > 0): the rates, then the ionization and the
c ...   recombination pairs with their gas species, each with the
c ...   inertial atoms' mirror when isupgon(igsp) = 1 (atom slot ifld+1)
        igsp = 0
        do ifld = 1, nhsp  # Hydrogen-only loop
         if (zi(ifld) > 0.) then  #calc only for hydrogen ions
          igsp = igsp + 1
          call co_rates_h(ixs1, ixf6, iys1, iyf6, ifld, igsp, icnuiz,
     .         isrecmon, icnucx, ifxnsgi, chioniz, sigvi_floor,
     .         cne_sgvi, cnuiz, cfrecom, cnucx, temin, mi(ifld), sigcx,
     .         rnn2cx, fnuizx, fnucxx, ne, te, ti, ni, ng, rtau,
     .         ne_sgvi, nuiz, nurc, nucx, nuix)
          call xp_ioniz_h(ixs1, ixf6, iys1, iyf6, ifld, igsp,
     .         isupgon(igsp), ingb, ngbackg(igsp), cfdiss, ng, nuiz,
     .         psorbgg, psorgc, psorc, psordis, msor)
          call xp_recomb_h(ixs1, ixf6, iys1, iyf6, ifld, igsp,
     .         isupgon(igsp), ni, nurc, psorxrc, psorrgc, msorxr)
         endif      #omit whole loop if zi(ifld) = 0. (neutrals)
        enddo       #end loop over hydrogen species (ifld)

c ...   The cell-averaged sources: a copy of the cell-centre ones
c ...   (ispsorave = 0) or their 5-point average (ispsorave > 0)
        igsp = 0
        do ifld = 1, nhsp  # Hydrogen-only loop
         if (zi(ifld) > 0.) then  #calc only for hydr ions, not neuts
           igsp = igsp + 1
           if (ispsorave.eq.0.) then  #use only single-cell value
             call src_copy_ps(ixs1, ixf6, iys1, iyf6, ifld, igsp,
     .            isupgon(igsp), psorgc, psorc, psorxrc, psorrgc,
     .            psorg, psor, psorxr, psorrg)
           elseif (ispsorave > 0.) then # use 5pt ave
c ...        the rows and columns of the average (§ 2.3 H2): the range,
c ...        the perturbed cell's plus-shape in a local evaluation, or the
c ...        chunk's with the parallel RHS
             if (xc < 0) then  #full RHS eval
               j2pwr = j2
               j5pwr = j5
               i2pwr = i2
               i5pwr = i5
             else  # Jacobian eval
               j2pwr = max(1, yc-1)
               j5pwr = min(ny, yc+1)
               i2pwr = max(1,ixm1(xc,yc))
               i5pwr = min(nx, ixp1(xc,yc))
             endif
             if (ParallelPandfCall.gt.0) then
                j2pwr = j2omp
                j5pwr = j5omp
                i2pwr = i2omp
                i5pwr = i5omp
             endif
             call src_smooth_ps(i2pwr, i5pwr, j2pwr, j5pwr, ifld, igsp,
     .            ispsorave, isupgon(igsp), psorgc, psorxrc, psorg,
     .            psorxr, psor, psorrg)
           endif       #if-loop on ipsorave
         endif         #omit whole loop if zi(ifld) = 0. (neutrals)
        enddo          #end loop over hydrogen species (ifld)

c ... Can now calc current from nucx since it is updated
      if (cfqyn .gt. 0.) call calc_curr_cx

c ... Ionization, recombination and CX of the impurity charge states
c ... (xp_imp_chain, bbb/pandf_pairs.m). Timed as one call (it was timed
c ... per cell: the same total, less the loop overhead)
        if (isimpon .ge. 5 .and. nzspt .gt. 0) then
          if (istimingon .eq. 1) tsimp = tick()
          call xp_imp_chain(ixs1, ixf6, iys1, iyf6, ismctab, iigsp,
     .         isupgon(1), sigvi_floor, cfcximp1, cfcximp2, cfmassfac,
     .         fnuizx, mi, mg, zi, znucl, ne, te, ti, ni, ng, up,
     .         psorbgg, psorg, psor, msor, psorcxg, psorrg, psorxr,
     .         msorxr, psorbgz, nuiz, nuix, nucxi, nucx, nueli, nuelg)
          if (istimingon .eq. 1) call timimpfj (tsimp, xc)
        endif            # end of if (isimpon .ge. 5 .and. nzspt .gt. 0)

c ... Add volume particle loss terms for quasi 1-D radial model
      if (l_parloss .le. 1e9) call co_parloss(ixs1, ixf6, iys1, iyf6,
     .     iysptrx, cfvlh, cfvli, l_parloss, zi, mi, te, ti, nuvl)

c ... Set up nuiz & sources for hydrogen molecular gas
      if (ishymol .eq. 1) then
         if (nhgsp .eq. 1) then
          call xerrab('*** nhgsp must exceed 1 for ishymol=1 ***')
        endif
c ...   ne_sgvi is the hydrogen loop's last value (I8: kept as today)
        call co_rates_h2(ixs1, ixf6, iys1, iyf6, ishymol, ismolcrm,
     .       cfizmol, sigvi_floor, fnuizx, ne_sgvi, mi(1), mg(2),
     .       kelighi(2), kelighg(2), ne, te, ni, ng, rtau, nuiz, nuix)
        call xp_h2_dissoc(ixs1, ixf6, iys1, iyf6, ishymol, ismolcrm,
     .       iigsp, isupgon(1), ingb, ngbackg(2), cfcrma, cfcrmi,
     .       ne, te, ng, nuiz, psorbgg, psorgc, psorg, psordisg,
     .       psordis, psor)
      endif  # end of loop for ishymol=1 (hydrogen molecules on)


c  *** Now integrate sources over cell volume if ishosor=1 & yl(neq+1)=-1,
c  *** where the last condition means this is only a full RHS eval, not
c  *** a Jacobian calculation (volave, bbb/oderhs.m: the term src_volave
c  *** of the design, already a routine with explicit arguments)

         if (ishosor.eq.1) then  #full RHS eval

           if (svrpkg.eq."cvode") then    # cannot access yl(neq+1)
            call xerrab('*** svrpkg=cvode not allowed for ishosor=1 **')
           endif

          if (yl(neq+1).lt.0) then  #full RHS eval

c ...    integ. sources over cells (but not for Jac) for higher-order accuracy

             do ifld = 1, nfsp  # loop over ions
                call volave(nx, ny, j2, j5, i2, i5, ixp1(0:nx+1,0:ny+1),
     .                 ixm1(0:nx+1,0:ny+1),fsprd, vol(0:nx+1,0:ny+1),
     .                 psor_tmpov(0:nx+1,0:ny+1), psor(0:nx+1,0:ny+1,ifld))
                call volave(nx, ny, j2, j5, i2, i5, ixp1(0:nx+1,0:ny+1),
     .                 ixm1(0:nx+1,0:ny+1), fsprd, vol(0:nx+1,0:ny+1),
     .                 psor_tmpov(0:nx+1,0:ny+1), psorxr(0:nx+1,0:ny+1,ifld))
             enddo

c *** Now do the gas
             do igsp = 1, ngsp  # now loop over gas species
                call volave(nx, ny, j2, j5, i2, i5, ixp1(0:nx+1,0:ny+1),
     .                ixm1(0:nx+1,0:ny+1), fsprd, vol(0:nx+1,0:ny+1),
     .                psor_tmpov(0:nx+1,0:ny+1), psorg(0:nx+1,0:ny+1,igsp))
                call volave(nx, ny, j2, j5, i2, i5, ixp1(0:nx+1,0:ny+1),
     .                ixm1(0:nx+1,0:ny+1), fsprd, vol(0:nx+1,0:ny+1),
     .                psor_tmpov(0:nx+1,0:ny+1), psorrg(0:nx+1,0:ny+1,igsp))
                call volave(nx, ny, j2, j5, i2, i5, ixp1(0:nx+1,0:ny+1),
     .                ixm1(0:nx+1,0:ny+1), fsprd, vol(0:nx+1,0:ny+1),
     .                psor_tmpov(0:nx+1,0:ny+1), psorcxg(0:nx+1,0:ny+1,igsp))
             enddo

          endif   # end of if (yl(neq+1).lt.0) test
         endif    # end of integrating over sources and ishosor test

      endif              # end of big loop starting if (ifixpsor .eq. 0)

c ... The fixed Gaussian source (ifixsrc) is added by calc_srcmod (stage
c ... 16, ni_src_fixed), which zeroes snic, seic and seec on the same
c ... range first: the copy that stood here was dead (§ 11 I14; nothing
c ... reads the three between stages 14 and 16), removed in T481 C4

      END SUBROUTINE calc_volumetric_sources


      SUBROUTINE co_rtau(rtauxfac, rtauyfac, rt_scal, ng, rtaux, rtauy,
     .                   rtau)
c     The Lyman-alpha optical depth factors: the neutral line density of
c     gas 1 summed along each row to the nearer plate (the two halves of
c     the row are independent) and along each column to the nearer wall,
c     and rtau = min(rtaux, rtauy). Non-local (§ 6.4): every cell of the
c     row and the column; the Jacobian window does not cover it (design
c     Q5: documented, not split, choices.md)
c REACH rtaux <- ng x row y 0:0 if rtauxfac > 0
c REACH rtauy <- ng x 0:0 y column if rtauxfac > 0
c REACH rtau <- ng x row y column if rtauxfac > 0
      implicit none
      use Dim, only: nx, ny, ngsp
      Use(Comgeo)         # static: dx, dy
      real, intent(in) :: rtauxfac, rtauyfac, rt_scal
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: rtaux(0:nx+1,0:ny+1)
      real, intent(inout) :: rtauy(0:nx+1,0:ny+1)
      real, intent(inout) :: rtau(0:nx+1,0:ny+1)
      integer ix, iy
      real rdumx, rdumy, dr1, dr2

CC .. FIRST GET THE POLOIDAL OPTICAL DEPTH FACTOR
c ------------------------------------------------
         do iy = 0, ny+1

c ... get optical-depth to left (ix=0) boundary
            rdumx = 0.
            do ix = 0, nx+1
               dr1  = 0.5*dx(ix,iy)
               dr2  = 0.5*dx(ix,iy)
               if(ix==(nx+1)/2) rdumx=0.  #make two plate regions independent
               rdumx = rdumx + rtauxfac*dr1*ng(ix,iy,1)
               rtaux(ix,iy) = rdumx*rt_scal
               rdumx = rdumx + rtauxfac*dr2*ng(ix,iy,1)
            enddo

c ... get optical-depth to right (ix=nx+1) bdry; initial selection of min rtaux
            rdumx = 0.
            do ix = nx+1, 0, -1
               dr1  = 0.5*dx(ix,iy)
               dr2  = 0.5*dx(ix,iy)
               if(ix==(nx+1)/2) rdumx=0.  #make two plate regions independent
               rdumx = rdumx + rtauxfac*dr1*ng(ix,iy,1)
               rtaux(ix,iy) = min(rdumx*rt_scal, rtaux(ix,iy))
               rdumx = rdumx + rtauxfac*dr2*ng(ix,iy,1)
            enddo
         enddo   # iy loop

CC .. NOW GET THE RADIAL OPTICAL DEPTH FACTOR
c --------------------------------------------
         do ix = 0, nx+1

c ... get optical-depth to inner (iy=0) bdry
            rdumy = 0.
            do iy = 0, ny+1
               dr1  = 0.5*dy(ix,iy)
               dr2  = 0.5*dy(ix,iy)
               rdumy = rdumy + rtauyfac*dr1*ng(ix,iy,1)
               rtauy(ix,iy) = rdumy*rt_scal
               rdumy = rdumy + rtauyfac*dr2*ng(ix,iy,1)
            enddo

c ... get optical-depth to outer (iy=ny+1) bdry; selection of min rtau
            rdumy = 0.
            do iy = ny+1, 0, -1
               dr1  = 0.5*dy(ix,iy)
               dr2  = 0.5*dy(ix,iy)
               rdumy = rdumy + rtauyfac*dr1*ng(ix,iy,1)
               rtauy(ix,iy) = min(rdumy*rt_scal, rtauy(ix,iy))
               rtau(ix,iy) = min(rtaux(ix,iy), rtauy(ix,iy))
               rdumy = rdumy + rtauyfac*dr2*ng(ix,iy,1)
            enddo
         enddo   # ix loop
      return
      END SUBROUTINE co_rtau


      SUBROUTINE co_rates_h(ixs, ixe, iys, iye, ifld, igsp, icnuiz,
     .     isrecmon, icnucx, ifxnsgi, chioniz, sigvi_floor, cne_sgvi,
     .     cnuiz, cfrecom, cnucx, temin, mif, sigcx, rnn2cx, fnuizx,
     .     fnucxx, ne, te, ti, ni, ng, rtau, ne_sgvi, nuiz, nurc, nucx,
     .     nuix)
c     The hydrogen rates of ion species ifld and its gas igsp on the
c     source region: ionization nuiz (icnuiz 0: rsa table, 1: cnuiz,
c     other: left as it is), recombination nurc (isrecmon), charge
c     exchange nucx (icnucx 0: rcx, 1: cnucx, 2: sigcx form, other: left)
c     and nuix. One loop per rate, the switches outside the loops.
c     ne_sgvi returns the last cell's density argument of rsa (icnuiz =
c     0): co_rates_h2 reads it (§ 11 I8, kept). Stored and restored in a
c     local evaluation: nuiz, nurc, nucx, nuix (jacobian_store_volsources)
c REACH nuiz <- ne x 0:0 y 0:0 ; te x 0:0 y 0:0 ; rtau x 0:0 y 0:0
c REACH nurc <- ne x 0:0 y 0:0 ; te x 0:0 y 0:0 ; rtau x 0:0 y 0:0
c REACH nucx <- ni x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; ng x 0:0 y 0:0
c REACH nuix <- ne x 0:0 y 0:0 ; te x 0:0 y 0:0 ; rtau x 0:0 y 0:0 ; ni x 0:0 y 0:0 ; ti x 0:0 y 0:0 ; ng x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      Use(Phyvar)         # static: ev, mp
      integer, intent(in) :: ixs, ixe, iys, iye, ifld, igsp
      integer, intent(in) :: icnuiz, isrecmon, icnucx, ifxnsgi
      real, intent(in) :: chioniz, sigvi_floor, cne_sgvi, cnuiz
      real, intent(in) :: cfrecom, cnucx, temin, mif, sigcx, rnn2cx
      real, intent(in) :: fnuizx, fnucxx
      real, intent(in) :: ne(0:nx+1,0:ny+1), te(0:nx+1,0:ny+1)
      real, intent(in) :: ti(0:nx+1,0:ny+1)
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: rtau(0:nx+1,0:ny+1)
      real, intent(inout) :: ne_sgvi
      real, intent(inout) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: nurc(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: nucx(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: nuix(0:nx+1,0:ny+1,1:ngsp)
      integer ix, iy
      real t0, t1
      real rsa, rra, rcx
      external rsa, rra, rcx

c     Ionization of neutral hydrogen by electrons and recombination--
      select case (icnuiz)
      case (0)
         if (ifxnsgi.eq.1) then   # fix density dependence
            do iy = iys, iye
               do ix = ixs, ixe
                  nuiz(ix,iy,igsp) = chioniz *  ne(ix,iy) * (
     .                           rsa(te(ix,iy),cne_sgvi,rtau(ix,iy),0)
     .                         + sigvi_floor )
               enddo
            enddo
            if (ixe.ge.ixs .and. iye.ge.iys) ne_sgvi = cne_sgvi
         else
            do iy = iys, iye
               do ix = ixs, ixe
                  nuiz(ix,iy,igsp) = chioniz *  ne(ix,iy) * (
     .                           rsa(te(ix,iy),ne(ix,iy),rtau(ix,iy),0)
     .                         + sigvi_floor )
               enddo
            enddo
            if (ixe.ge.ixs .and. iye.ge.iys) ne_sgvi = ne(ixe,iye)
         endif
      case (1)
         do iy = iys, iye
            do ix = ixs, ixe
               nuiz(ix,iy,igsp) = cnuiz
            enddo
         enddo
      end select
      if (isrecmon == 1) then
         do iy = iys, iye
            do ix = ixs, ixe
               nurc(ix,iy,igsp) = cfrecom * ne(ix,iy)
     .                         * rra(te(ix,iy),ne(ix,iy),rtau(ix,iy),1)
            enddo
         enddo
      else
         do iy = iys, iye
            do ix = ixs, ixe
               nurc(ix,iy,igsp) = 0.
            enddo
         enddo
      endif

c     Charge exchange on neutral hydrogen --
      select case (icnucx)
      case (0)
         do iy = iys, iye
            do ix = ixs, ixe
	         t0 = max(ti(ix,iy),temin*ev)
ccc   we omit the weak velocity dependence as it brings in ni(ix+1) in Jac
                 t1 = t0/(mif/mp)
                 nucx(ix,iy,igsp) = ni(ix,iy,ifld) * rcx(t1,ni(ix,iy,ifld),1)
            enddo
         enddo
      case (1)
         do iy = iys, iye
            do ix = ixs, ixe
                 nucx(ix,iy,igsp) = cnucx
            enddo
         enddo
      case (2)
         do iy = iys, iye
            do ix = ixs, ixe
	         t0 = max(ti(ix,iy),temin*ev)
                 nucx(ix,iy,igsp) = sqrt(t0/mif)*
     .                         sigcx*(ni(ix,iy,ifld)+rnn2cx*ng(ix,iy,igsp))
            enddo
         enddo
      end select
      do iy = iys, iye
         do ix = ixs, ixe
              nuix(ix,iy,igsp) = fnuizx*nuiz(ix,iy,igsp) +
     .                           fnucxx*nucx(ix,iy,igsp)
                              #dont use neutral-neutral collisions here
         enddo
      enddo
      return
      END SUBROUTINE co_rates_h


      SUBROUTINE src_copy_ps(ixs, ixe, iys, iye, ifld, igsp, imirror,
     .     psorgc, psorc, psorxrc, psorrgc, psorg, psor, psorxr, psorrg)
c     The cell sources of hydrogen ion ifld and gas igsp without
c     smoothing (ispsorave = 0): the cell-centre values; the inertial
c     atoms (imirror = 1, slot ifld+1) take the ions' with the opposite sign
c REACH psorg <- psorgc x 0:0 y 0:0 if ispsorave == 0
c REACH psor <- psorc x 0:0 y 0:0 if ispsorave == 0
c REACH psorxr <- psorxrc x 0:0 y 0:0 if ispsorave == 0
c REACH psorrg <- psorrgc x 0:0 y 0:0 if ispsorave == 0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      integer, intent(in) :: ixs, ixe, iys, iye, ifld, igsp, imirror
      real, intent(in) :: psorgc(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: psorc(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: psorxrc(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: psorrgc(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: psorg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: psor(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: psorxr(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: psorrg(0:nx+1,0:ny+1,1:ngsp)
      integer ix, iy
      do iy = iys, iye
         do ix = ixs, ixe
            psorg(ix,iy,igsp) = psorgc(ix,iy,igsp)
            psor(ix,iy,ifld) =  psorc(ix,iy,ifld)
            psorxr(ix,iy,ifld) = psorxrc(ix,iy,ifld)
            psorrg(ix,iy,igsp) = psorrgc(ix,iy,igsp)
         enddo
      enddo
      if (imirror .eq. 1) then   # inertia gas is ifld+1
         do iy = iys, iye
            do ix = ixs, ixe
               psor(ix,iy,ifld+1)= -psor(ix,iy,ifld)
               psorxr(ix,iy,ifld+1)= -psorxr(ix,iy,ifld)
            enddo
         enddo
      endif
      return
      END SUBROUTINE src_copy_ps


      SUBROUTINE src_smooth_ps(ixs, ixe, iys, iye, ifld, igsp, cfave,
     .     imirror, psorgc, psorxrc, psorg, psorxr, psor, psorrg)
c     The 5-point (plus-shape) average of the cell-centre sources of
c     hydrogen ion ifld and gas igsp, weight cfave = ispsorave; psor and
c     psorrg are the pair partners' values; the inertial atoms (imirror
c     = 1, slot ifld+1) take the ions' with the opposite sign. The range is
c     the dispatch's (§ 2.3 H2), not the source region
c REACH psorg <- psorgc x -1:+1 y -1:+1 if ispsorave > 0
c REACH psor <- psorgc x -1:+1 y -1:+1 if ispsorave > 0
c REACH psorxr <- psorxrc x -1:+1 y -1:+1 if ispsorave > 0
c REACH psorrg <- psorxrc x -1:+1 y -1:+1 if ispsorave > 0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      use Selec, only: ixm1, ixp1
      Use(Comgeo)         # static: vol
      integer, intent(in) :: ixs, ixe, iys, iye, ifld, igsp, imirror
      real, intent(in) :: cfave
      real, intent(in) :: psorgc(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: psorxrc(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: psorg(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: psorxr(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: psor(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: psorrg(0:nx+1,0:ny+1,1:ngsp)
      integer ix, iy, ix1, ix2
      do iy = iys, iye
         do ix = ixs, ixe
            ix1 = ixm1(ix,iy)
            ix2 = ixp1(ix,iy)
            psorg(ix,iy,igsp) = (1.-cfave*0.5)*
     .                                  psorgc(ix,iy,igsp)+
     .                               0.125*cfave*vol(ix,iy)*
     .                          ( psorgc(ix,iy-1,igsp)/vol(ix,iy-1) +
     .                            psorgc(ix,iy+1,igsp)/vol(ix,iy+1) +
     .                            psorgc(ix1,iy,igsp)/vol(ix1,iy)   +
     .                            psorgc(ix2,iy,igsp)/vol(ix2,iy) )
            psorxr(ix,iy,ifld) = (1.-cfave*0.5)*
     .                                 psorxrc(ix,iy,ifld) +
     .                                  0.125*cfave*vol(ix,iy)*
     .                           ( psorxrc(ix,iy-1,ifld)/vol(ix,iy-1) +
     .                             psorxrc(ix,iy+1,ifld)/vol(ix,iy+1) +
     .                             psorxrc(ix1,iy,ifld)/vol(ix1,iy)   +
     .                             psorxrc(ix2,iy,ifld)/vol(ix2,iy) )
            psor(ix,iy,ifld) = -psorg(ix,iy,igsp)
            psorrg(ix,iy,igsp) = -psorxr(ix,iy,ifld)
         enddo
      enddo
      if (imirror .eq. 1) then   # inertia gas is ifld+1
         do iy = iys, iye
            do ix = ixs, ixe
               psor(ix,iy,ifld+1)= -psor(ix,iy,ifld)
               psorxr(ix,iy,ifld+1)= -psorxr(ix,iy,ifld)
            enddo
         enddo
      endif
      return
      END SUBROUTINE src_smooth_ps


      SUBROUTINE co_parloss(ixs, ixe, iys, iye, iysptrx, cfvlh, cfvli,
     .     l_parloss, zi, mi, te, ti, nuvl)
c     The volume parallel-loss rate of the quasi 1-D radial model: 0 on
c     the closed rows iy <= iysptrx (inside the LCFS), the sound-speed
c     rate over l_parloss outside (the row test split into two row ranges)
c REACH nuvl <- te x 0:0 y 0:0 ; ti x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, nfsp
      integer, intent(in) :: ixs, ixe, iys, iye, iysptrx
      real, intent(in) :: cfvlh, cfvli(1:nisp), l_parloss
      real, intent(in) :: zi(1:nisp), mi(1:nisp)
      real, intent(in) :: te(0:nx+1,0:ny+1), ti(0:nx+1,0:ny+1)
      real, intent(inout) :: nuvl(0:nx+1,0:ny+1,1:nisp)
      integer ix, iy, ifld
      do iy = iys, min(iye, iysptrx)  # core region has no loss
         do ix = ixs, ixe
            do ifld = 1, nfsp
               nuvl(ix,iy,ifld) = 0.
            enddo
         enddo
      enddo
      do iy = max(iys, iysptrx+1), iye
         do ix = ixs, ixe
            do ifld = 1, nfsp
                nuvl(ix,iy,ifld) = ( cfvlh*
     .                             sqrt((te(ix,iy)+ti(ix,iy))/mi(1))+
     .                             cfvli(ifld)*
     .              sqrt((zi(ifld)*te(ix,iy)+ti(ix,iy))/mi(ifld)) ) /
     .                                                      l_parloss
            enddo
         enddo
      enddo
      return
      END SUBROUTINE co_parloss


      SUBROUTINE co_rates_h2(ixs, ixe, iys, iye, ishymol, ismolcrm,
     .     cfizmol, sigvi_floor, fnuizx, ne_sgvi, mi1, mg2, keli2,
     .     kelg2, ne, te, ni, ng, rtau, nuiz, nuix)
c     The hydrogen molecules' (gas 2) dissociation and ionization rate
c     nuiz(,,2) (rsa/svdiss, or the CRM rate with ismolcrm = 1) and nuix(,,2)
c     with the elastic collisions on ions and atoms. ne_sgvi is
c     co_rates_h's last value (§ 11 I8). Stored and restored in a local
c     evaluation: nuiz, nuix. Non-local reach not in the REACH lines
c     (documented as co_rtau's, review I1-m1): with ishymol = 1 and
c     ifxnsgi = 0, nuiz(,,2) and nuix(,,2) read ne at the last cell
c     (ixe,iye) of the source region through ne_sgvi, which is one cell
c     in a local evaluation (the I8 lag)
c REACH nuiz <- ne x 0:0 y 0:0 ; te x 0:0 y 0:0 ; rtau x 0:0 y 0:0
c REACH nuix <- ne x 0:0 y 0:0 ; te x 0:0 y 0:0 ; rtau x 0:0 y 0:0 ; ni x 0:0 y 0:0 ; ng x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      integer, intent(in) :: ixs, ixe, iys, iye, ishymol
      real, intent(in) :: ismolcrm
      real, intent(in) :: cfizmol, sigvi_floor, fnuizx, ne_sgvi
      real, intent(in) :: mi1, mg2, keli2, kelg2
      real, intent(in) :: ne(0:nx+1,0:ny+1), te(0:nx+1,0:ny+1)
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: rtau(0:nx+1,0:ny+1)
      real, intent(inout) :: nuiz(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: nuix(0:nx+1,0:ny+1,1:ngsp)
      integer ix, iy
      real massfac
      real rsa, svdiss, sv_crumpet
      external rsa, svdiss, sv_crumpet
        do iy = iys, iye
         do ix = ixs, ixe
           nuiz(ix,iy,2) =
     .          ne(ix,iy) * (
     .              (1-ishymol*ismolcrm)*(svdiss( te(ix,iy) )
     .              + cfizmol*rsa(te(ix,iy),ne_sgvi,rtau(ix,iy),0)
     .              + sigvi_floor )
     .          ) - ishymol*ismolcrm*sv_crumpet( te(ix,iy), ne(ix,iy),10)
           massfac = 16*mi1/(3*(mg2+mi1))
           nuix(ix,iy,2)= fnuizx*nuiz(ix,iy,2) +
     .                           massfac*( keli2*ni(ix,iy,1)+
     .                                     kelg2*ng(ix,iy,1) )
c ...  molecule-molecule collisions would enter viscosity, not nuix
         enddo
        enddo
      return
      END SUBROUTINE co_rates_h2


      SUBROUTINE ni_src_fixed(ixs, ixe, iys, iye, a1n, b1n, c1n, a1i,
     .     b1i, c1i, a1e, b1e, c1e, xxsrc, yysrc, snic, seic, seec)
c     The fixed Gaussian sources (ifixsrc) of ion species 1, ion and
c     electron energy, centred at (xxsrc, yysrc). ACCUM snic, seic, seec
c     (added after their zeroing in calc_srcmod)
      implicit none
      use Dim, only: nx, ny, nisp
      Use(Comgeo)         # static: vol, xcs, yyc
      Use(Phyvar)         # static: ev
      integer, intent(in) :: ixs, ixe, iys, iye
      real, intent(in) :: a1n, b1n, c1n, a1i, b1i, c1i, a1e, b1e, c1e
      real, intent(in) :: xxsrc, yysrc
      real, intent(inout) :: snic(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: seic(0:nx+1,0:ny+1), seec(0:nx+1,0:ny+1)
      integer ix, iy
         do iy = iys, iye
            do ix = ixs, ixe
               snic(ix,iy,1) = snic(ix,iy,1) + vol(ix,iy) * a1n *
     .                          exp(-b1n*(xcs(ix)-xxsrc)**2) *
     .                          exp(-c1n*(yyc(iy)-yysrc)**2)
               seic(ix,iy) = seic(ix,iy) + vol(ix,iy) * a1i * ev *
     .                          exp(-b1i*(xcs(ix)-xxsrc)**2) *
     .                          exp(-c1i*(yyc(iy)-yysrc)**2)
               seec(ix,iy) = seec(ix,iy) + vol(ix,iy) * a1e * ev *
     .                          exp(-b1e*(xcs(ix)-xxsrc)**2) *
     .                          exp(-c1e*(yyc(iy)-yysrc)**2)
            end do
        end do
      return
      END SUBROUTINE ni_src_fixed



      SUBROUTINE calc_srcmod
      IMPLICIT NONE
      Use(Selec)
      Use(Dim)
      Use(Rhsides)
      Use(Share)
      Use(Compla)
      Use(Comgeo)
      Use(Conduc)
      Use(Fixsrc)
      Use(UEpar)
      Use(Coefeq)
      Use(Comtra)
      Use(Phyvar)
      Use(Imprad)
      Use(Timing)
      Use(Xpoint_indices)
      Use(PandfTiming)
      Use(Lsode)
      Use(Bcond)
      Use(Gradients)
      Use(Cfric)
      Use(Comflo)
      Use(Jacobian_restore)
      integer iy, ix, ifld, igsp, j2pwr, j5pwr, i2pwr, i5pwr, 
     .  ix1, ix2, jg, ifld_lcs, jz, ifld_fcs, izch,  z1fac, 
     .  iyp1, iym1, iy1
      real rdumx, dr1, dr2, rdumy, ne_sgvi, t0, t1, tsimp, nevol, ngvol, 
     .  krecz, kcxrz, kionz0, kionz, kcxrzig, niz_floor, pscx0, massfac, 
     .  kionm, krecm, kcxrm, pxri, tsnpg, t1old, t2old, t1new, t2new, 
     .  vyiy0, vyiym1, v2ix0, v2ixm1, t2, nexface, nizm_floor, tv
      real rsa, rra, rcx, tick, svdiss, sv_crumpet, tock, ave
      external rsa, rra, rcx, svdiss, sv_crumpet
      real veyanom, fan0, fanm1, fdd0, fddm1, erx0, erxm1
      external veyanom
      ave(t0,t1) = 2*t0*t1 / (cutlo+t0+t1)
************************************************************************
*   We Calculate the source terms now.
************************************************************************
*  ---------------------------------------------------------------------
*  Coefficients for the source terms.
*  ---------------------------------------------------------------------


      do iy = j2omp, j5omp
         do ix = i2omp, i5omp
            do ifld = 1, nfsp
               snic(ix,iy,ifld) = 0.0
            enddo
            do ifld = 1, nusp
               smoc(ix,iy,ifld) = 0.0
            enddo
            seec(ix,iy) = 0.0
            seic(ix,iy) = 0.0
         end do
        end do

*****************************************************************
*  Other volume sources calculated in old SRCMOD
*****************************************************************
*  ---------------------------------------------------------------------
*  electron-ion transfer terms and an
*  approximation to the ion-ion thermal force.
*  cfw: For the neutral momentum eq there is also a v_gas*grad(p_gas)
*       term which is evaluated using ng, ti and gpiy
*  ---------------------------------------------------------------------
*-----------------------------------------------------------------------
*  -- Calculates the fixed source if it is on
*-----------------------------------------------------------------------

      if (ifixsrc .ne. 0) call ni_src_fixed(i2omp, i5omp, j2omp, j5omp,
     .     a1n, b1n, c1n, a1i, b1i, c1i, a1e, b1e, c1e, xxsrc, yysrc,
     .     snic, seic, seec)




*  -- Set up electron parallel contribution to seec & smoc
c ... limiter_tip_work (bbb/pandf_boundary.m, T400) repeats the radial
c ... v.grad(p) terms of seec and seic below: a change here belongs there
      do iy = j2omp, j5omp
         do ix = i2omp, i5omp
            ix1 = ixm1(ix,iy)
            ix2 = ixp1(ix,iy)
            nexface = 0.5*(ne(ix2,iy)+ne(ix,iy))
            t1old =.5*cvgp*(upe(ix,iy)*rrv(ix,iy)*
     .          ave(gx(ix,iy),gx(ix2,iy))*gpex(ix,iy)/gxf(ix,iy) +
     .          upe(ix1,iy)*rrv(ix1,iy)*
     .          ave(gx(ix,iy),gx(ix1,iy))*gpex(ix1,iy)/gxf(ix1,iy) )
            t2old = 1.e-20* 0.25*(fqp(ix,iy)+fqp(ix1,iy))*
     .          (ex(ix,iy)+ex(ix1,iy))/gx(ix,iy)
            iyp1 = min(iy+1,ny+1)
            iym1 = max(iy-1,0)
            t1new = .5*cvgp*( vex(ix,iy)*
     .          ave(gx(ix,iy),gx(ix2,iy))*gpex(ix,iy)/gxf(ix,iy) +
     .          vex(ix1,iy)*
     .          ave(gx(ix,iy),gx(ix1,iy))*gpex(ix1,iy)/gxf(ix1,iy) )
c ...       each radial face's own vey, as t1new and the ions (T435);
c ...       isfoldan = 1 (T464-17): without vey's anomalous part, which
c ...       floye convects as cfloye*Te*Gamma_e with no p div(v) work
            fan0 = 0.
            fanm1 = 0.
            if (isfoldan == 1) then
               fan0 = veyanom(ix,iy)
               fanm1 = veyanom(ix,iym1)
            endif
            t2new = .5*cvgp*( (vey(ix,iy)-fan0)*
     .          ave(gy(ix,iy),gy(ix,iyp1))*gpey(ix,iy)/gyf(ix,iy) +
     .          (vey(ix,iym1)-fanm1)*
     .          ave(gy(ix,iy),gy(ix,iym1))*gpey(ix,iym1)/gyf(ix,iym1)
     .                                                            )
            seec(ix,iy) = seec(ix,iy)
     .          + (t1old*vol(ix,iy) - t2old)*oldseec
     .          + ((t1new+t2new)*vol(ix,iy))*(1-oldseec)
c ...       cferan (probe T464-19, default 0): the work of the mean radial
c ...       E on the electrons' anomalous radial flux, e*Gamma_an.grad(phi),
c ...       half of each adjacent y face; the ions get the opposite
            if (cferan .ne. 0.) then
               erx0 = veyanom(ix,iy)*0.5*(ney0(ix,iy)+ney1(ix,iy))*
     .              sy(ix,iy)*(phiy1(ix,iy)-phiy0(ix,iy))
               erxm1 = veyanom(ix,iym1)*0.5*(ney0(ix,iym1)+
     .              ney1(ix,iym1))*sy(ix,iym1)*
     .              (phiy1(ix,iym1)-phiy0(ix,iym1))
               seec(ix,iy) = seec(ix,iy) +
     .              cferan*fluxfacy*qe*0.5*(erx0+erxm1)
               seic(ix,iy) = seic(ix,iy) -
     .              cferan*fluxfacy*qe*0.5*(erx0+erxm1)
            endif
            if (nusp-isupgon(1).eq.1) smoc(ix,iy,1)=(( -cpgx*gpex(ix,iy)-
     .                   qe*nexface*gpondpotx(ix,iy) )*rrv(ix,iy)  +
     .                     pondomfpare_use(ix,iy) )*sx(ix,iy)/gxf(ix,iy)
         enddo 
      enddo

*  -- Now loop over all ion species for seec, seic, and smoc --

      do ifld = 1, nusp  #not nfsp; up only for ifld<=nusp
* ------ *
        if(zi(ifld) > 1.e-20) then  #only ions here; atoms follow
* ------ *
*     -- coupling in the x-direction --
*     -- (note sign change in pondomfpari_use term starting 031722)
           do iy = j2omp, j5omp
             do ix = i2omp, i5omp
               ix1 = ixm1(ix,iy)
               ix2 = ixp1(ix,iy)
               tv = gpix(ix ,iy,ifld)/gxf(ix,iy)
               t1 = gpix(ix1,iy,ifld)/gxf(ix1,iy)
               t1 = .5*cvgp*( up(ix,iy,ifld)*rrv(ix,iy)*
     .                                 ave(gx(ix2,iy),gx(ix,iy))*tv
     .                      + up(ix1,iy,ifld)*rrv(ix1,iy)*
     .                                 ave(gx(ix,iy),gx(ix1,iy))*t1 )
               seic(ix,iy) = seic(ix,iy) + cfvgpx(ifld)*t1*vol(ix,iy)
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
c...  Add friction part of Q_e here
               tv = 0.25*(frice(ix,iy)+frice(ix1,iy))*
     .              ( upe(ix,iy)     + upe(ix1,iy) -
     .              upi(ix,iy,ifld) - upi(ix1,iy,ifld) )
               seec(ix,iy) = seec(ix,iy) - zi(ifld)**2*ni(ix,iy,ifld)*
     .                                        tv*vol(ix,iy)/nz2(ix,iy)
               
            end do
        end do

*     -- coupling in the x & y-directions --
           do iy = j2omp, j5omp
            do ix = i2, i5
             if (isgpye == 0) then
               ix1 = ixm1(ix,iy)
               ix2 = ixp1(ix,iy)
               vyiy0 = fracvgpgp*vygp(ix,iy,ifld) 
     .                    +(1.-fracvgpgp)*vycb(ix,iy,ifld)
               vyiym1 = fracvgpgp*vygp(ix,iy-1,ifld) 
     .                    +(1.-fracvgpgp)*vycb(ix,iy-1,ifld)
               v2ix0 = fracvgpgp*v2xgp(ix,iy,ifld) 
     .                    +(1.-fracvgpgp)*v2cb(ix,iy,ifld)
               v2ixm1 = fracvgpgp*v2xgp(ix1,iy,ifld) 
     .                    +(1.-fracvgpgp)*v2cb(ix1,iy,ifld)
c ...          isfoldan = 1 (T464-17): without vygp's anomalous vydd,
c ...          which floyi convects as cfloyi*Ti*Gamma_i (seic and seec)
               fdd0 = 0.
               fddm1 = 0.
               if (isfoldan == 1) then
                  fdd0 = vydd(ix,iy,ifld)
                  fddm1 = vydd(ix,iy-1,ifld)
               endif
               t1 =.5*cvgp*( (vygp(ix,iy,ifld)-fdd0)*gpiy(ix,iy,ifld) +
     .                 (vygp(ix,iy-1,ifld)-fddm1)*gpiy(ix,iy-1,ifld) +
     .                    v2xgp(ix ,iy,ifld)*ave(gx(ix,iy),gx(ix2,iy))*
     .                               gpix(ix ,iy,ifld)/gxf(ix ,iy) +    
     .                    v2xgp(ix1,iy,ifld)*ave(gx(ix,iy),gx(ix1,iy))*
     .                               gpix(ix1,iy,ifld)/gxf(ix1,iy) )     
               t2 = t1
             elseif (isgpye == 1) then    # Old B2 model with Jperp=0
               t1 = -0.5*( vy(ix,iy  ,ifld)*gpey(ix,iy  ) +
     .                     vy(ix,iy-1,ifld)*gpey(ix,iy-1) )
               t2 = t1
             elseif (isgpye == 2) then    # Knoll expression
               t1 = -0.5*( vy(ix,iy  ,ifld)*gpey(ix,iy  ) +
     .                     vy(ix,iy-1,ifld)*gpey(ix,iy-1) )
c ...          no ion part (t2 was left unset; limiter_tip_work: 0) (T437)
               t2 = 0.
             endif
             seec(ix,iy) = seec(ix,iy) - fluxfacy*t1 * vol(ix,iy)
             seic(ix,iy) = seic(ix,iy) + fluxfacy*cfvgpy(ifld)*t2*
     .                                                     vol(ix,iy)
            end do
        end do

        endif  #test on zi(ifld) > 0, so only ion terms
        end do  #ifld loop over ion species

c ... Now include seic contribution from hydrogen atoms if isupgon=1
c ... Then "ion" species 2 (redundant as gas species 1) is hydr atom

c ... Nested: Fortran need not short-circuit .and., and zi(2) is absent when nisp = 1 (T141)
      if(isupgon(1)==1) then
      if(zi(2)<1.e-20) then # .and. istgon(1)==0) then 
        if(cfvgpx(2) > 0.) then
          do iy = j2omp, j5omp
            do ix = i2omp, i5omp
              ix1 = ixm1(ix,iy)
              ix2 = ixp1(ix,iy)
              iy1 = max(0,iy-1)
              seic(ix,iy) = seic(ix,iy) + cftiexclg
     .                                   *0.5*cfvgpx(2)*( 
     .                       uuxg(ix, iy,1)*gpix(ix,iy,2) +
     .                       uuxg(ix1,iy,1)*gpix(ix1,iy,2) )*vol(ix,iy)
              seic(ix,iy) = seic(ix,iy) + cftiexclg
     .                                   *0.5*cfvgpy(2)*( 
     .                        vyg(ix, iy,1)*gpiy(ix,iy,2) +
     .                        vyg(ix,iy1,1)*gpiy(ix,iy1,2) )*vol(ix,iy)
            enddo
          enddo
        else  # Here if cfvgpx(2)=0, old vpar_g*grad_Pg only => ifld=2
          do iy = j2omp, j5omp
            do ix = i2omp, i5omp
               ix1 = ixm1(ix,iy)
               ix2 = ixp1(ix,iy)
               tv = gpix(ix ,iy,2)/gxf(ix,iy)
               t1 = gpix(ix1,iy,2)/gxf(ix1,iy)
               t1 = .5*cvgp*( up(ix,iy,2)*rrv(ix,iy)*
     .                               ave(gx(ix2,iy),gx(ix,iy))*tv
     .                    + up(ix1,iy,2)*rrv(ix1,iy)*
     .                               ave(gx(ix,iy),gx(ix1,iy))*t1 )
               seic(ix,iy) = seic(ix,iy) + cftiexclg*t1*vol(ix,iy)
            enddo
          enddo
        endif  #test on cfvgpx(2) > 0 or = 0
      endif   #test for inertial neutrals
      endif   #test on isupgon(1)



      END SUBROUTINE calc_srcmod


      SUBROUTINE calc_plasma_particle_residuals
c     Stage 31 (T481 C5): the ion and inertial-atom continuity residual
c     resco, assembled per species by ni_asm in today's two passes
c     (sources, then the flux divergence), then the Monte Carlo neutral
c     flux of the atom slot (ni_asm_mcflux). The species switch zi is a
c     branch here (the atom slot's MC source is the ion slot's with the
c     opposite sign, its divergence carries cfneutdiv*cfneutdiv_fng)
c STAGE 31 OUT resco,sng_ue IN snic,sniv,ni,volpsor,psor,psorxr,psori,nuvl,voljcsor,uesor_ni,fnix,fniy,fngx_ue,fngy_ue,ng,ti
      IMPLICIT NONE
      Use(Dim)
      Use(Selec)
      Use(UEpar)
      Use(Rhsides)
      Use(Compla)
      Use(Volsrc)
      Use(Coefeq)
      Use(MCN_sources)
      Use(Conduc)
      Use(Comgeo)
      Use(Phyvar)
      Use(Comflo)
      Use(Comtra)
      Use(Ext_neutrals)
      integer ifld

*  -- compute the residual if isnion = 1 --

      do ifld = 1, nfsp
         if (zi(ifld) .ne. 0) then # IJ 2016 skip if neutral zi(ifld)=0
            call ni_asm(i2omp, i5pomp, j2omp, j5omp, ifld, 1, ifld, 0,
     .           cfneut, cfneutsor_ni, cnsor, cmneut, cfneutdiv,
     .           cfneutdiv_fng, fluxfacy, isnionxy, snic, sniv, ni,
     .           volpsor, psor, psorxr, psori, nuvl, voljcsor, uesor_ni,
     .           fnix, fniy, resco)
         else # IJ 2016 zi==0, assume neutral->ifld and ion->ifld-1
            call ni_asm(i2omp, i5pomp, j2omp, j5omp, ifld, -1, ifld-1,
     .           1, cfneut, cfneutsor_ni, cnsor, cmneut, cfneutdiv,
     .           cfneutdiv_fng, fluxfacy, isnionxy, snic, sniv, ni,
     .           volpsor, psor, psorxr, psori, nuvl, voljcsor, uesor_ni,
     .           fnix, fniy, resco)
c ... IJ 2016/10/19 add MC neutral flux if flags set
            if (get_neutral_moments .and. cmneutdiv_fng .ne. 0.0)
     .         call ni_asm_mcflux(i2omp, i5pomp, j2omp, j5omp, ifld,
     .              cmneutdiv, cmneutdiv_fng, fluxfacy, isnionxy,
     .              fngx_ue, fngy_ue, ng, ti, sng_ue, resco)
         endif
      enddo       # end of ifld loop
      END SUBROUTINE calc_plasma_particle_residuals


      SUBROUTINE ni_asm(ixs, ixe, iys, iye, ifld, isgn, jsor, ineu,
     .     cfneut, cfneutsor_ni, cnsor, cmneut, cfneutdiv, cfneutdiv_fng,
     .     fluxfacy, isnionxy, snic, sniv, ni, volpsor, psor, psorxr,
     .     psori, nuvl, voljcsor, uesor_ni, fnix, fniy, resco)
c     The continuity residual of species ifld on the cells with an ni
c     equation (isnionxy = 1), in today's two passes and expression order:
c     resco = snic + sniv*ni + volpsor + cfneut*cfneutsor_ni*cnsor*(psor,
c     psorxr, psori each) - nuvl*vol*ni + voljcsor/qe, plus isgn = +1 or
c     minus isgn = -1 times cmneut*uesor_ni(,,jsor) (the MC source; the
c     atom slot takes the ion slot's, § 11 I3 fixed in T481); then minus
c     the divergence (fnix(ix)-fnix(ixm1)) + fluxfacy*(fniy(iy)-fniy(iy-1)),
c     times cfneutdiv*cfneutdiv_fng for an inertial atom (ineu = 1)
c REACH resco <- fnix x -1:0 y 0:0 ; fniy x 0:0 y -1:0
c REACH resco <- ni x 0:0 y 0:0 ; snic x 0:0 y 0:0 ; sniv x 0:0 y 0:0 ; volpsor x 0:0 y 0:0
c REACH resco <- psor x 0:0 y 0:0 ; psorxr x 0:0 y 0:0 ; psori x 0:0 y 0:0 ; nuvl x 0:0 y 0:0
c REACH resco <- voljcsor x 0:0 y 0:0 ; uesor_ni x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp
      use Selec, only: ixm1
      Use(Comgeo)         # static: vol
      Use(Phyvar)         # static: qe
      integer, intent(in) :: ixs, ixe, iys, iye, ifld, isgn, jsor, ineu
      real, intent(in) :: cfneut, cfneutsor_ni, cnsor, cmneut
      real, intent(in) :: cfneutdiv, cfneutdiv_fng, fluxfacy
      integer, intent(in) :: isnionxy(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: snic(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: sniv(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: volpsor(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: psor(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: psorxr(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: psori(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: nuvl(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: voljcsor(0:nx+1,0:ny+1)
      real, intent(in) :: uesor_ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: fnix(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: fniy(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: resco(0:nx+1,0:ny+1,1:nisp)
      integer ix, iy, ix1

c ... pass 1: the sources and the MC source (sign by species kind)
      if (isgn .gt. 0) then
       do iy = iys, iye
         do ix = ixs, ixe
	   if(isnionxy(ix,iy,ifld) == 1) then
              resco(ix,iy,ifld) =
     .           snic(ix,iy,ifld)+sniv(ix,iy,ifld)*ni(ix,iy,ifld) +
     .           volpsor(ix,iy,ifld) +
     .           cfneut * cfneutsor_ni * cnsor * psor(ix,iy,ifld) +
     .           cfneut * cfneutsor_ni * cnsor * psorxr(ix,iy,ifld) +
     .           cfneut * cfneutsor_ni * cnsor * psori(ix,iy,ifld) -
     .           nuvl(ix,iy,ifld)*vol(ix,iy)*ni(ix,iy,ifld) +
     .           voljcsor(ix,iy)/qe
              resco(ix,iy,ifld) = resco(ix,iy,ifld) + cmneut * uesor_ni(ix,iy,jsor)
           endif
          end do
        end do
      else
       do iy = iys, iye
         do ix = ixs, ixe
	   if(isnionxy(ix,iy,ifld) == 1) then
              resco(ix,iy,ifld) =
     .           snic(ix,iy,ifld)+sniv(ix,iy,ifld)*ni(ix,iy,ifld) +
     .           volpsor(ix,iy,ifld) +
     .           cfneut * cfneutsor_ni * cnsor * psor(ix,iy,ifld) +
     .           cfneut * cfneutsor_ni * cnsor * psorxr(ix,iy,ifld) +
     .           cfneut * cfneutsor_ni * cnsor * psori(ix,iy,ifld) -
     .           nuvl(ix,iy,ifld)*vol(ix,iy)*ni(ix,iy,ifld) +
     .           voljcsor(ix,iy)/qe
              resco(ix,iy,ifld) = resco(ix,iy,ifld) - cmneut * uesor_ni(ix,iy,jsor)
           endif
          end do
        end do
      endif

c ... pass 2: the flux divergence (the atom slot scaled by cfneutdiv*cfneutdiv_fng)
      if (ineu .eq. 0) then
       do iy = iys, iye
         do ix = ixs, ixe
	       if(isnionxy(ix,iy,ifld) == 1) then
              ix1 = ixm1(ix,iy)
                 resco(ix,iy,ifld) = resco(ix,iy,ifld)
     .                                   - ( (fnix(ix,iy,ifld) - fnix(ix1,iy, ifld))
     .                            + fluxfacy*(fniy(ix,iy,ifld) - fniy(ix,iy-1,ifld)) )
           endif
          end do
        end do
      else
       do iy = iys, iye
         do ix = ixs, ixe
	       if(isnionxy(ix,iy,ifld) == 1) then
              ix1 = ixm1(ix,iy)
                 resco(ix,iy,ifld) = resco(ix,iy,ifld)
     .              - cfneutdiv*cfneutdiv_fng*( (fnix(ix,iy,ifld)-fnix(ix1,iy, ifld))
     .                               + fluxfacy*(fniy(ix,iy,ifld)-fniy(ix,iy-1,ifld)) )
           endif
          end do
        end do
      endif
      return
      END SUBROUTINE ni_asm


      SUBROUTINE ni_asm_mcflux(ixs, ixe, iys, iye, ifld, cmneutdiv,
     .     cmneutdiv_fng, fluxfacy, isnionxy, fngx_ue, fngy_ue, ng, ti,
     .     sng_ue, resco)
c     The Monte Carlo neutral flux of the atom slot ifld (get_neutral_
c     moments with cmneutdiv_fng .ne. 0): sng_ue(,,1) = -div(fngx_ue,
c     fngy_ue) of the main ions' slot 1, added to resco times
c     cmneutdiv*cmneutdiv_fng on the cells with an ni equation
c REACH resco <- fngx_ue x -1:0 y 0:0 ; fngy_ue x 0:0 y -1:0 ; ng x 0:0 y 0:0 ; ti x 0:0 y 0:0 if get_neutral_moments == 1 and cmneutdiv_fng != 0
c REACH sng_ue <- fngx_ue x -1:0 y 0:0 ; fngy_ue x 0:0 y -1:0 ; ng x 0:0 y 0:0 ; ti x 0:0 y 0:0 if get_neutral_moments == 1 and cmneutdiv_fng != 0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      use MCN_dim, only: nfl
      use Selec, only: ixm1
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(in) :: cmneutdiv, cmneutdiv_fng, fluxfacy
      integer, intent(in) :: isnionxy(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: fngx_ue(0:nx+1,0:ny+1,1:nfl)
      real, intent(in) :: fngy_ue(0:nx+1,0:ny+1,1:nfl)
      real, intent(in) :: ng(0:nx+1,0:ny+1,1:ngsp)
      real, intent(in) :: ti(0:nx+1,0:ny+1)
      real, intent(inout) :: sng_ue(0:nx+1,0:ny+1,1:nfl)
      real, intent(inout) :: resco(0:nx+1,0:ny+1,1:nisp)
      integer ix, iy, ix1, jfld
       do iy = iys, iye
         do ix = ixs, ixe
	       if(isnionxy(ix,iy,ifld) == 1) then
              ix1 = ixm1(ix,iy)
                    jfld=1  ## assume main ions in ifld=1
                    sng_ue(ix,iy,jfld) = - ( (fngx_ue(ix,iy,jfld) - fngx_ue(ix1,iy, jfld))
     .                        +   fluxfacy*(fngy_ue(ix,iy,jfld) - fngy_ue(ix,iy-1,jfld)) )
     .                        *( (ng(ix,iy,jfld)*ti(ix,iy))/(ng(ix,iy,jfld)*ti(ix,iy)) )
                    resco(ix,iy,ifld) = resco(ix,iy,ifld) +
     .                                  cmneutdiv*cmneutdiv_fng*sng_ue(ix,iy,jfld)
           endif
          end do
        end do
      return
      END SUBROUTINE ni_asm_mcflux


      SUBROUTINE calc_plasma_transport
c     Stage 22 (T481 C3): the ion particle fluxes fnix and fniy, by the
c     kernels below in today's order: per species the x transport
c     (methnx), the x limiter, the atoms' fnix from fngx, the face zeroing;
c     the y transport (methny) and limiter, or the inertial atoms' fniy
c     from fngy; fniy(,ny+1) = 0; then the 4th-order radial flux.
c STAGE 22 OUT fnix,fnixcb,fniy,fniycb,fniy4ord,uu,vytan IN ni,uu,v2cb,niy0,niy1,vy,vycb,fngx,fngy
      IMPLICIT NONE
      Use(Dim)
      Use(UEpar)
      Use(Selec)
      Use(Compla)
      Use(Comgeo)
      Use(Comflo)
      Use(Share)
      Use(Coefeq)
      Use(Bfield)
      Use(Indices_domain_dcl)
      Use(Xpoint_indices)
      Use(Comtra)
      Use(Bcond)
      integer ifld, methnx, methny, ix, iy, nrect, ngf, nreg, nbz, nsym
      integer irect(3,(nx+2)*(ny+2)), ireg(3,(nx+2)*(ny+2)),
     .        igf(3,(nx+2)*(ny+2)), isg(0:nx+1,0:ny+1),
     .        ibz(2,5*(ny+2)), isym(2,3*(ny+2))

c ... Method digits, once per call (§ 3.4)
      methnx = mod(methn, 10)
      methny = methn/10

c ... The x faces of the range, one run per row
      call rng_rect(i1momp, i5pomp, j4omp, j8omp, nrect, irect)

c ... Faces zeroed after the x fluxes, per row of the range, in today's
c ... order: the symmetry plane nxc-1:nxc+1 (fnix, uu, vytan), the limiter
c ... face ix_lim above iy_lims, the face ixrb(1)+1 of a disconnected
c ... double null (fnix only)
      nbz = 0
      nsym = 0
      do iy = j4omp, j8omp
         if ((isudsym==1.or.geometry.eq.'dnXtarget') .and. nxc > 1) then
            do ix = nxc-1, nxc+1
               nsym = nsym + 1
               isym(1,nsym) = ix
               isym(2,nsym) = iy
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

      do ifld = 1, nfsp
c ...    x faces: the inertial atoms take fngx(,,1) on the faces with
c ...    1-rrv > 1e-4 when ineudif .ne. 0; the regular kernels run on the
c ...    other faces (the complement list: they write fnixcb too)
         if (zi(ifld).eq.0. .and. ineudif.ne.0) then
            do iy = j4omp, j8omp
               do ix = i1momp, i5pomp
                  isg(ix,iy) = 0
                  if (1.-rrv(ix,iy) > 1.e-4) isg(ix,iy) = 1
               enddo
            enddo
            call rng_runs(i1momp, i5pomp, j4omp, j8omp, isg, 0,
     .                    nreg, ireg)
            call rng_runs(i1momp, i5pomp, j4omp, j8omp, isg, 1,
     .                    ngf, igf)
            call ni_fx_kern(nreg, ireg, ifld, methnx)
            if (ngf .gt. 0) call ni_fx_from_gas(ngf, igf, ifld,
     .                                           fngx, fnix)
         else
            call ni_fx_kern(nrect, irect, ifld, methnx)
         endif
         call bc_fx_zero(nbz, ibz, ifld, nisp, fnix)
         call bc_fx_zero(nsym, isym, ifld, nisp, uu)
         call bc_fx_zero(nsym, isym, ifld, nisp, vytan)

c ...    y faces: inertial atoms follow the gas index (fngy(,,ifld-1))
         if (zi(ifld).eq.0.) then
            call ni_fy_from_gas(i4omp, i8pomp, j1omp1, j5omp, ifld,
     .                          fngy, fniy)
         else
            select case (methny)
            case (2)
               call ni_fy_central(i4omp, i8pomp, j1omp1, j5omp, ifld,
     .                    cnfy, niy0, niy1, vy, vycb, fniy, fniycb)
            case (3)
               call ni_fy_upwind(i4omp, i8pomp, j1omp1, j5omp, ifld,
     .                    cnfy, niy0, niy1, vy, vycb, fniy, fniycb)
            case default
               call ni_fy_tra(i4omp, i8pomp, j1omp1, j5omp, ifld,
     .                    methny, cnfy, niy0, niy1, vy, vycb, fniy,
     .                    fniycb)
            end select
            call ni_fy_lim(i4omp, i8pomp, j1omp1, j5omp, ifld,
     .                     nlimiy(ifld), ni, vy, fniy)
         endif

c ... cosmetic setting of fniy - not used
         do ix = i4omp, i8omp
            fniy(ix,ny+1,ifld) = 0.0e0
         enddo
      enddo

c ... Add rad flux of 4th order diff operator; damp grid-scale oscillations
c ... (rows j2p:j5m limit fniy4ord to iy = 1:ny-1)
      do ifld = 1, nfsp
        if (abs(dif4order(ifld)) > 1.e-50) call ni_fy_4ord(i4omp,
     .        i8omp, j2p, j5m, ifld, dif4order(ifld), ni, fniy4ord,
     .        fniy)
      enddo

      END SUBROUTINE calc_plasma_transport


      SUBROUTINE ni_fx_kern(nrun, irun, ifld, methnx)
c     Dispatch helper of stage 22, not a term (no REACH lines): the x
c     transport of species ifld on a run list, by method (central, upwind,
c     the rest), then the x limiter on the same faces. The pandf arrays
c     reach the terms ni_fx_* as their arguments; this helper only names
c     them (T481 C5, review minor of C3).
      IMPLICIT NONE
      Use(Dim)
      Use(Compla)
      Use(Comflo)
      Use(UEpar)
      Use(Coefeq)
      integer, intent(in) :: nrun, irun(3,*), ifld, methnx
      select case (methnx)
      case (2)
         call ni_fx_central(nrun, irun, ifld, cnfx, ni, uu, v2cb,
     .                      fnix, fnixcb)
      case (3)
         call ni_fx_upwind(nrun, irun, ifld, cnfx, ni, uu, v2cb,
     .                     fnix, fnixcb)
      case default
         call ni_fx_tra(nrun, irun, ifld, methnx, cnfx, ni, uu, v2cb,
     .                  fnix, fnixcb)
      end select
c ... The limiter on every regular face, nlimix = 0 included (fnix/1 is
c ... exact; skipping it would change only a 0/0 face)
      call ni_fx_lim(nrun, irun, ifld, nlimix(ifld), ni, fnix)
      return
      END SUBROUTINE ni_fx_kern


      SUBROUTINE ni_fx_central(nrun, irun, ifld, cnfx, ni, uu, v2cb,
     .                         fnix, fnixcb)
c     fnix, fnixcb with the face density (ni(ix)+ni(ixp1))/2 (methnx = 2)
c REACH fnix <- ni x 0:+1 y 0:0 ; uu x 0:0 y 0:0
c REACH fnixcb <- ni x 0:+1 y 0:0 ; v2cb x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp
      use Selec, only: ixp1
      Use(Comgeo)         # static: sx
      Use(Bfield)         # static: rbfbt
      integer, intent(in) :: nrun, irun(3,*), ifld
      real, intent(in) :: cnfx
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: uu(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: v2cb(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fnix(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fnixcb(0:nx+1,0:ny+1,1:nisp)
      integer ir, ix, iy, ix2
      real t2
      do ir = 1, nrun
         iy = irun(1,ir)
         do ix = irun(2,ir), irun(3,ir)
            ix2 = ixp1(ix,iy)
            t2 = ( ni(ix, iy,ifld) + ni(ix2,iy,ifld) ) / 2
            fnix(ix,iy,ifld) = cnfx*uu(ix,iy,ifld) * sx(ix,iy) * t2
            fnixcb(ix,iy,ifld)=cnfx*sx(ix,iy) * t2 * 0.5*
     .              (rbfbt(ix,iy) + rbfbt(ix2,iy))*v2cb(ix,iy,ifld)
         enddo
      enddo
      return
      END SUBROUTINE ni_fx_central


      SUBROUTINE ni_fx_upwind(nrun, irun, ifld, cnfx, ni, uu, v2cb,
     .                        fnix, fnixcb)
c     fnix, fnixcb with the upwind face density on the sign of uu
c     (methnx = 3)
c REACH fnix <- ni x 0:+1 y 0:0 ; uu x 0:0 y 0:0
c REACH fnixcb <- ni x 0:+1 y 0:0 ; uu x 0:0 y 0:0 ; v2cb x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp
      use Selec, only: ixp1
      Use(Comgeo)         # static: sx
      Use(Bfield)         # static: rbfbt
      integer, intent(in) :: nrun, irun(3,*), ifld
      real, intent(in) :: cnfx
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: uu(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: v2cb(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fnix(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fnixcb(0:nx+1,0:ny+1,1:nisp)
      integer ir, ix, iy, ix2
      real t2
      do ir = 1, nrun
         iy = irun(1,ir)
         do ix = irun(2,ir), irun(3,ir)
            ix2 = ixp1(ix,iy)
            if( uu(ix,iy,ifld) .ge. 0.) then
               t2 = ni(ix,iy,ifld)
            else
               t2 = ni(ix2,iy,ifld)
            endif
            fnix(ix,iy,ifld) = cnfx*uu(ix,iy,ifld) * sx(ix,iy) * t2
            fnixcb(ix,iy,ifld)=cnfx*sx(ix,iy) * t2 * 0.5*
     .              (rbfbt(ix,iy) + rbfbt(ix2,iy))*v2cb(ix,iy,ifld)
         enddo
      enddo
      return
      END SUBROUTINE ni_fx_upwind


      SUBROUTINE ni_fx_tra(nrun, irun, ifld, methnx, cnfx, ni, uu, v2cb,
     .                     fnix, fnixcb)
c     fnix, fnixcb for the remaining methods: 6, log central; any other,
c     the interpolated or harmonic average on the sign of wind*gradient
c REACH fnix <- ni x 0:+1 y 0:0 ; uu x 0:0 y 0:0
c REACH fnixcb <- ni x 0:+1 y 0:0 ; uu x 0:0 y 0:0 ; v2cb x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp
      use Selec, only: ixp1
      Use(Comgeo)         # static: sx, gx
      Use(Bfield)         # static: rbfbt
      Use(Share)          # static: cutlo
      integer, intent(in) :: nrun, irun(3,*), ifld, methnx
      real, intent(in) :: cnfx
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: uu(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: v2cb(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fnix(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fnixcb(0:nx+1,0:ny+1,1:nisp)
      integer ir, ix, iy, ix2
      real t0, t1, t2
      if (methnx .eq. 6) then   # log central differencing
         do ir = 1, nrun
            iy = irun(1,ir)
            do ix = irun(2,ir), irun(3,ir)
               ix2 = ixp1(ix,iy)
               t2 = exp(0.5*
     .             ( log(ni(ix,iy,ifld)) + log(ni(ix2,iy,ifld)) ))
               fnix(ix,iy,ifld) = cnfx*uu(ix,iy,ifld) * sx(ix,iy) * t2
               fnixcb(ix,iy,ifld)=cnfx*sx(ix,iy) * t2 * 0.5*
     .                 (rbfbt(ix,iy) + rbfbt(ix2,iy))*v2cb(ix,iy,ifld)
            enddo
         enddo
      else   # interp. ave or harmonic ave depending on wind*grad
         do ir = 1, nrun
            iy = irun(1,ir)
            do ix = irun(2,ir), irun(3,ir)
               ix2 = ixp1(ix,iy)
               t0 = ( ni(ix, iy,ifld)*gx(ix, iy) +
     .                ni(ix2,iy,ifld)*gx(ix2,iy) ) /
     .                                   ( gx(ix,iy)+gx(ix2,iy) )
               t1 = ( gx(ix,iy)+gx(ix2,iy) ) * ni(ix,iy,ifld) *
     .                ni(ix2,iy,ifld) / ( cutlo + ni(ix,iy,ifld)*
     .                gx(ix2,iy) + ni(ix2,iy,ifld)*gx(ix,iy) )
               if( uu(ix,iy,ifld)*(ni(ix,iy,ifld)-ni(ix2,iy,ifld))
     .                                                  .ge. 0.) then
                  t2 = t0
               else
                  t2 = t1
               endif
               fnix(ix,iy,ifld) = cnfx*uu(ix,iy,ifld) * sx(ix,iy) * t2
               fnixcb(ix,iy,ifld)=cnfx*sx(ix,iy) * t2 * 0.5*
     .                 (rbfbt(ix,iy) + rbfbt(ix2,iy))*v2cb(ix,iy,ifld)
            enddo
         enddo
      endif
      return
      END SUBROUTINE ni_fx_tra


      SUBROUTINE ni_fx_lim(nrun, irun, ifld, cflim, ni, fnix)
c     The x flux limiter against density pump-out: fnix/sqrt(1 +
c     (cflim*ni/ni2)**2 + (cflim*ni2/ni)**2), cflim = nlimix(ifld)
c REACH fnix <- ni x 0:+1 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp
      use Selec, only: ixp1
      integer, intent(in) :: nrun, irun(3,*), ifld
      real, intent(in) :: cflim
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fnix(0:nx+1,0:ny+1,1:nisp)
      integer ir, ix, iy, ix2
      do ir = 1, nrun
         iy = irun(1,ir)
         do ix = irun(2,ir), irun(3,ir)
            ix2 = ixp1(ix,iy)
            fnix(ix,iy,ifld) = fnix(ix,iy,ifld)/sqrt( 1 +
     .              (cflim*ni(ix ,iy,ifld)/ni(ix2,iy,ifld))**2 +
     .              (cflim*ni(ix2,iy,ifld)/ni(ix ,iy,ifld))**2 )
         enddo
      enddo
      return
      END SUBROUTINE ni_fx_lim


      SUBROUTINE ni_fx_from_gas(nrun, irun, ifld, fngx, fnix)
c     The inertial atoms' x flux is the gas flux fngx(,,1) on the listed
c     faces (those with 1-rrv > 1e-4 when ineudif .ne. 0)
c REACH fnix <- fngx x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      integer, intent(in) :: nrun, irun(3,*), ifld
      real, intent(in) :: fngx(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: fnix(0:nx+1,0:ny+1,1:nisp)
      integer ir, ix, iy
      do ir = 1, nrun
         iy = irun(1,ir)
         do ix = irun(2,ir), irun(3,ir)
            fnix(ix,iy,ifld) = fngx(ix,iy,1)
         enddo
      enddo
      return
      END SUBROUTINE ni_fx_from_gas


      SUBROUTINE bc_fx_zero(nf, iface, ifld, nsp, a)
c     Zeroes a(ix,iy,ifld) on a face list iface(1:2,1:nf) = (ix, iy); nsp
c     is the species dimension of a (nisp for the ion faces, ngsp for the
c     gas faces of stage 32)
      implicit none
      use Dim, only: nx, ny
      integer, intent(in) :: nf, iface(2,*), ifld, nsp
      real, intent(inout) :: a(0:nx+1,0:ny+1,1:nsp)
      integer i
      do i = 1, nf
         a(iface(1,i),iface(2,i),ifld) = 0.
      enddo
      return
      END SUBROUTINE bc_fx_zero


      SUBROUTINE ni_fy_central(ixs, ixe, iys, iye, ifld, cnfy, niy0,
     .                         niy1, vy, vycb, fniy, fniycb)
c     fniy, fniycb with the face density (niy0+niy1)/2 (methny = 2);
c     niy0/niy1 are convsr_aux2's interpolants on each side of the face
c REACH fniy <- niy0 x 0:0 y 0:0 ; niy1 x 0:0 y 0:0 ; vy x 0:0 y 0:0
c REACH fniycb <- niy0 x 0:0 y 0:0 ; niy1 x 0:0 y 0:0 ; vycb x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp
      Use(Comgeo)         # static: sy
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(in) :: cnfy
      real, intent(in) :: niy0(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: niy1(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: vy(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: vycb(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fniy(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fniycb(0:nx+1,0:ny+1,1:nisp)
      integer ix, iy
      real t2
      do iy = iys, iye
         do ix = ixs, ixe
            t2 = ( niy0(ix,iy,ifld) + niy1(ix,iy,ifld) ) / 2
            fniy(ix,iy,ifld) = cnfy*vy(ix,iy,ifld)*sy(ix,iy)*t2
            fniycb(ix,iy,ifld) = cnfy*vycb(ix,iy,ifld)*sy(ix,iy)*t2
         enddo
      enddo
      return
      END SUBROUTINE ni_fy_central


      SUBROUTINE ni_fy_upwind(ixs, ixe, iys, iye, ifld, cnfy, niy0,
     .                        niy1, vy, vycb, fniy, fniycb)
c     fniy, fniycb with the upwind face density on the sign of vy
c     (methny = 3)
c REACH fniy <- niy0 x 0:0 y 0:0 ; niy1 x 0:0 y 0:0 ; vy x 0:0 y 0:0
c REACH fniycb <- niy0 x 0:0 y 0:0 ; niy1 x 0:0 y 0:0 ; vy x 0:0 y 0:0 ; vycb x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp
      Use(Comgeo)         # static: sy
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(in) :: cnfy
      real, intent(in) :: niy0(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: niy1(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: vy(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: vycb(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fniy(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fniycb(0:nx+1,0:ny+1,1:nisp)
      integer ix, iy
      real t2
      do iy = iys, iye
         do ix = ixs, ixe
            if( vy(ix,iy,ifld) .ge. 0.) then
               t2 = niy0(ix,iy,ifld)
            else
               t2 = niy1(ix,iy,ifld)
            endif
            fniy(ix,iy,ifld) = cnfy*vy(ix,iy,ifld)*sy(ix,iy)*t2
            fniycb(ix,iy,ifld) = cnfy*vycb(ix,iy,ifld)*sy(ix,iy)*t2
         enddo
      enddo
      return
      END SUBROUTINE ni_fy_upwind


      SUBROUTINE ni_fy_tra(ixs, ixe, iys, iye, ifld, methny, cnfy, niy0,
     .                     niy1, vy, vycb, fniy, fniycb)
c     fniy, fniycb for the remaining methods: 6, log central; any other,
c     the interpolated or harmonic average on the sign of wind*gradient
c REACH fniy <- niy0 x 0:0 y 0:0 ; niy1 x 0:0 y 0:0 ; vy x 0:0 y 0:0
c REACH fniycb <- niy0 x 0:0 y 0:0 ; niy1 x 0:0 y 0:0 ; vy x 0:0 y 0:0 ; vycb x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp
      Use(Comgeo)         # static: sy, gy
      Use(Share)          # static: cutlo
      integer, intent(in) :: ixs, ixe, iys, iye, ifld, methny
      real, intent(in) :: cnfy
      real, intent(in) :: niy0(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: niy1(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: vy(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: vycb(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fniy(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fniycb(0:nx+1,0:ny+1,1:nisp)
      integer ix, iy
      real t0, t1, t2
      if (methny .eq. 6) then   # log central differencing
         do iy = iys, iye
            do ix = ixs, ixe
               t2 = exp( 0.5*
     .             (log(niy0(ix,iy,ifld))+log(niy1(ix,iy,ifld))) )
               fniy(ix,iy,ifld) = cnfy*vy(ix,iy,ifld)*sy(ix,iy)*t2
               fniycb(ix,iy,ifld) = cnfy*vycb(ix,iy,ifld)*sy(ix,iy)*t2
            enddo
         enddo
      else    # interp. ave or harmonic ave depending on wind*grad
         do iy = iys, iye
            do ix = ixs, ixe
               t0 = ( niy0(ix,iy,ifld)*gy(ix,iy  ) +
     .              niy1(ix,iy,ifld)*gy(ix,iy+1) ) /
     .              ( gy(ix,iy)+gy(ix,iy+1) )
               t1 = ( gy(ix,iy)+gy(ix,iy+1) ) * niy0(ix,iy,ifld)*
     .              niy1(ix,iy,ifld) / ( cutlo + niy0(ix,iy,ifld)*
     .              gy(ix,iy+1) + niy1(ix,iy,ifld)*gy(ix,iy) )
               if( (niy0(ix,iy,ifld)-niy1(ix,iy,ifld))*
     .              vy(ix,iy,ifld) .ge. 0.) then
                  t2 = t0
               else
                  t2 = t1
               endif
               fniy(ix,iy,ifld) = cnfy*vy(ix,iy,ifld)*sy(ix,iy)*t2
               fniycb(ix,iy,ifld) = cnfy*vycb(ix,iy,ifld)*sy(ix,iy)*t2
            enddo
         enddo
      endif
      return
      END SUBROUTINE ni_fy_tra


      SUBROUTINE ni_fy_lim(ixs, ixe, iys, iye, ifld, cflim, ni, vy,
     .                     fniy)
c     The y flux limiter where the flux runs up the gradient:
c     fniy/(1 + (cflim/ni(iy+1))**2 + (cflim/ni(iy))**2), cflim =
c     nlimiy(ifld)
c REACH fniy <- ni x 0:0 y 0:+1 ; vy x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(in) :: cflim
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: vy(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fniy(0:nx+1,0:ny+1,1:nisp)
      integer ix, iy
      do iy = iys, iye
         do ix = ixs, ixe
            if (vy(ix,iy,ifld)*(ni(ix,iy,ifld)-ni(ix,iy+1,ifld))
     .                                                   .lt. 0.) then
               fniy(ix,iy,ifld) = fniy(ix,iy,ifld)/( 1 +
     .                            (cflim/ni(ix,iy+1,ifld))**2 +
     .                            (cflim/ni(ix,iy  ,ifld))**2 )
            endif
         enddo
      enddo
      return
      END SUBROUTINE ni_fy_lim


      SUBROUTINE ni_fy_from_gas(ixs, ixe, iys, iye, ifld, fngy, fniy)
c     The inertial atoms' y flux is the gas flux of the gas index below
c     the species: fniy(,,ifld) = fngy(,,ifld-1)
c REACH fniy <- fngy x 0:0 y 0:0
      implicit none
      use Dim, only: nx, ny, nisp, ngsp
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(in) :: fngy(0:nx+1,0:ny+1,1:ngsp)
      real, intent(inout) :: fniy(0:nx+1,0:ny+1,1:nisp)
      integer ix, iy
      do iy = iys, iye
         do ix = ixs, ixe
            fniy(ix,iy,ifld) = fngy(ix,iy,ifld-1)
         enddo
      enddo
      return
      END SUBROUTINE ni_fy_from_gas


      SUBROUTINE ni_fy_4ord(ixs, ixe, iys, iye, ifld, dif4, ni,
     .                      fniy4ord, fniy)
c     The 4th-order radial flux fniy4ord = dif4*d3ni/dy3*sy/gyf**2,
c     added to fniy; iy-1 and iy+2 clipped to 0:ny+1
c REACH fniy4ord <- ni x 0:0 y -1:+2 if dif4order != 0
c REACH fniy <- ni x 0:0 y -1:+2 if dif4order != 0
      implicit none
      use Dim, only: nx, ny, nisp
      Use(Comgeo)         # static: gy, gyf, sy
      integer, intent(in) :: ixs, ixe, iys, iye, ifld
      real, intent(in) :: dif4
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fniy4ord(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fniy(0:nx+1,0:ny+1,1:nisp)
      integer ix, iy, iym1, iyp1, iyp2
      real dndym1, dndy0, dndyp1, d2ndy20, d2ndy2p1, d3ndy3
      do iy = iys, iye
         iym1 = max(iy-1,0)
         iyp1 = min(iy+1,ny+1)
         iyp2 = min(iy+2,ny+1)
         do ix = ixs, ixe
            dndym1 = (ni(ix,iy,ifld)-ni(ix,iym1,ifld))*gyf(ix,iym1)
            dndy0 = (ni(ix,iyp1,ifld)-ni(ix,iy,ifld))*gyf(ix,iy)
            dndyp1 = (ni(ix,iyp2,ifld)-ni(ix,iyp1,ifld))*gyf(ix,iyp1)
            d2ndy20 = (dndy0 - dndym1)*gy(ix,iy)
            d2ndy2p1 = (dndyp1 - dndy0)*gy(ix,iyp1)
            d3ndy3 = (d2ndy2p1 - d2ndy20)*gyf(ix,iy)
            fniy4ord(ix,iy,ifld) = dif4*d3ndy3*sy(ix,iy)/
     .                                               gyf(ix,iy)**2
            fniy(ix,iy,ifld) = fniy(ix,iy,ifld) + fniy4ord(ix,iy,ifld)
         enddo
      enddo
      return
      END SUBROUTINE ni_fy_4ord


      SUBROUTINE calc_fniycbo
c     Stage 23 (T481 C3): the core-boundary correction fniycbo of the
c     radial flux for grad_B and grad_P effects, per species
c STAGE 23 OUT fniycbo IN ni,vycb,vycp
      IMPLICIT NONE
      Use(Dim)
      Use(UEpar)
      Use(Compla)
      Use(Comflo)
      Use(Coefeq)
      Use(Bcond)
      integer ifld
      fniycbo = 0.0
      do ifld = 1, nfsp
         call ni_fy_corecbo(ifld, cfniybbo, cfybf, cfniydbo, cfydd,
     .                      isfniycbozero(ifld), ni, vycb, vycp,
     .                      fniycbo)
      enddo
      END SUBROUTINE calc_fniycbo


      SUBROUTINE ni_fy_corecbo(ifld, cfbbo, cfb, cfdbo, cfd, iszero,
     .                         ni, vycb, vycp, fniycbo)
c     fniycbo(:,ifld) = ni*sy*((1-cfbbo)*cfb*vycb - cfdbo*(1-cfd)*vycp)
c     at iy = 0, then normalized on the core ring (isixcore) to zero net
c     flow (iszero > 0) or zeroed there (iszero < 0). The core is the ring
c     isixcore (bbb/geometry.m), not (ixpt1(jx),ixpt2(jx)]: the two differ
c     for snowflake45/75/105/135 and dnXtarget (tracker T299). One SUM per
c     contiguous segment of isixcore, in ascending ix, so the sum is bit
c     for bit the former one wherever the segments are those ranges.
c REACH fniycbo <- ni x ring y 0:0 ; vycb x ring y 0:0 ; vycp x ring y 0:0
      implicit none
      use Dim, only: nx, ny, nisp
      Use(Comgeo)         # static: sy, isixcore
      integer, intent(in) :: ifld
      real, intent(in) :: cfbbo, cfb, cfdbo, cfd, iszero
      real, intent(in) :: ni(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: vycb(0:nx+1,0:ny+1,1:nisp)
      real, intent(in) :: vycp(0:nx+1,0:ny+1,1:nisp)
      real, intent(inout) :: fniycbo(0:nx+1,1:nisp)
      integer ix, ixseg
      real sycore, corecells, fniycboave
      fniycbo(:,ifld) = ( ni(:,0,ifld)*sy(:,0) ) *
     .                       ( (1-cfbbo)*cfb*vycb(:,0,ifld) -
     .                          cfdbo*(1-cfd)*vycp(:,0,ifld) )
      if (iszero .gt. 0) then
         fniycboave = 0
         corecells = 0
         sycore = 0
         ixseg = 0
         do ix = 0, nx+1
            if (isixcore(ix) .eq. 1) then
               if (ix .eq. 0) then
                  ixseg = ix
               elseif (isixcore(ix-1) .ne. 1) then
                  ixseg = ix
               endif
               if (ix .eq. nx+1) then
                  fniycboave = fniycboave + SUM(fniycbo(ixseg:ix, ifld))
                  corecells = corecells + (ix - ixseg + 1)
               elseif (isixcore(ix+1) .ne. 1) then
                  fniycboave = fniycboave + SUM(fniycbo(ixseg:ix, ifld))
                  corecells = corecells + (ix - ixseg + 1)
               endif
            endif
         enddo
         fniycboave = fniycboave / corecells
         do ix = 0, nx+1
            if (isixcore(ix) .eq. 1) then
               fniycbo(ix, ifld) = fniycbo(ix, ifld) - iszero*fniycboave
            endif
         enddo
      else if (iszero .lt. 0) then
         do ix = 0, nx+1
            if (isixcore(ix) .eq. 1) fniycbo(ix, ifld) = 0
         enddo
      end if
      return
      END SUBROUTINE ni_fy_corecbo


      real function veyanom(ix, iy)
c ... The anomalous (vydd) part of the electron radial velocity vey on the
c ... y face (ix,iy), as calc_elec_velocities builds vey (co_vel_e_vey,
c ... bc_vel_e_vey): the ion-charge weighted vydd; vydd(,,1) alone on
c ... iy = 0 with isnewpot = 1 and on the isybdrywd wall faces. Reads
c ... only arrays pandf has set; writes nothing (isfoldan, T464-17).
      IMPLICIT NONE
      Use(Dim)
      Use(Compla)
      Use(UEpar)
      Use(Bcond)
      integer ix, iy, ifld
      real sumq
      sumq = 0.
      do ifld = 1, nfsp
         if (zi(ifld) > 0.) sumq = sumq + vydd(ix,iy,ifld)*zi(ifld)*
     .                     0.5*( niy0(ix,iy,ifld)+niy1(ix,iy,ifld) )
      enddo
      veyanom = sumq/(0.5*( ney0(ix,iy)+ney1(ix,iy) ))
      if (iy == 0 .and. isnewpot == 1) veyanom = vydd(ix,0,1)
      if (isybdrywd == 1) then
         if (iy == 0 .and. matwalli(ix) > 0) veyanom = vydd(ix,0,1)
         if (iy == ny .and. matwallo(ix) > 0) veyanom = vydd(ix,ny,1)
      endif
      return
      end
