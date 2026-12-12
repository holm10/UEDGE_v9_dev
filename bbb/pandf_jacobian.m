c!include "bbb.h"
c!include "../com/com.h"
c!include "../mppl.h"
c!include "../sptodp.h"

      SUBROUTINE jacobian_store_volsources(xc, yc)
      IMPLICIT NONE
      Use(Jacobian_restore)
      Use(Rhsides)
      Use(Dim)
      Use(Conduc)
      integer xc, yc
      integer ifld, igsp      

c...  Initialize save-variables if this is a Jacobian (xc,yc > -1)
c...  The terms of stage 14 that write these (co_rates_h, co_rates_h2,
c...  xp_ioniz_h, xp_recomb_h, xp_imp_chain, xp_h2_dissoc;
c...  bbb/pandf_plasma_continuity.m, bbb/pandf_pairs.m) list them in their
c...  headers; jacobian_reset restores them (T481 C4)
cc            write(*,*) 'Just after psordisold; xc,yc=',xc,yc
            do ifld = 1, nfsp
               psordisold(ifld) = psordis(xc,yc, ifld)
               psorold(ifld) = psorc(xc,yc,ifld)
               psorxrold(ifld) = psorxr(xc,yc,ifld)
               msorold(ifld) = msor(xc,yc,ifld)
               msorxrold(ifld) = msorxr(xc,yc,ifld)
               nucxiold(ifld) = nucxi(xc,yc,ifld)
               nueliold(ifld) = nueli(xc,yc,ifld)
            enddo
c ...       Slot 2 of psordis is written in pandf even when nfsp = 1 (T141)
            if (nfsp .lt. 2) psordisold(2) = psordis(xc,yc,2)
            do igsp = 1, ngsp
               nucxold(igsp) = nucx(xc,yc,igsp)
               nurcold(igsp) = nurc(xc,yc,igsp)
               nuizold(igsp) = nuiz(xc,yc,igsp)
               nuixold(igsp) = nuix(xc,yc,igsp)
               nuelgold(igsp) = nuelg(xc,yc,igsp)
               psorgold(igsp) = psorgc(xc,yc,igsp)
               psorrgold(igsp) = psorrgc(xc,yc,igsp)
               psorcxgold(igsp) = psorcxgc(xc,yc,igsp)
            enddo

      END SUBROUTINE jacobian_store_volsources

      SUBROUTINE jacobian_store_momentum(xc, yc)
      IMPLICIT NONE
      Use(Selec)
      Use(Jacobian_restore)
      Use(Comflo)
      Use(Cfric)
      Use(Compla)
      Use(Dim)
      Use(Imprad)               # isimpon
      Use(Xpoint_indices)       # ixlb, ixrb
      Use(Indices_domain_dcl)   # ixmnbcl, ixmxbcl
      Use(UEpar)                # isphion, isphiofft
      integer xc, yc
      integer ix1, ifld, k, is, jx, ixpl, iy, isbnd

         ix1 = ixm1(xc,yc)
         fqpom = fqp(ix1,yc)
         friceom = frice(ix1,yc)
         upeom = upe(ix1,yc)
         fqpo = fqp(xc,yc)
         friceo = frice(xc,yc)
         upeo = upe(xc,yc)
         do ifld = 1, nfsp
            friciom(ifld) = frici(ix1,yc,ifld)    # dimension req. nfsp<101
            upiom(ifld) = upi(ix1,yc,ifld)
            uupom(ifld) = uup(ix1,yc,ifld)
            fricio(ifld) = frici(xc,yc,ifld)
            upio(ifld) = upi(xc,yc,ifld)
            uupo(ifld) = uup(xc,yc,ifld)
         enddo

c ... The plate faces inside the calc_fqp window (xc-xlinc-1 .. xc+xrinc), on
c ... rows yc-1 .. yc+1: calc_fqp recomputes fqp there in a local evaluation,
c ... so calc_friction recomputes their friction (friction_plate_face; the
c ... plate-face frice reads fqp, and fqp at the plate reads v2ce and gpey
c ... at iy+-1). Store the unperturbed values; jacobian_reset restores them.
c ... Same plate-face conditions as calc_fqp (pandf_potencur.m). (T291)
         do jx = 1, nxptmx
            do is = 1, 2
               do k = 1, 3
                  isplfo(k,is,jx) = 0
               enddo
            enddo
         enddo
         if ((isimpon .eq. 6 .or. isimpon .eq. 7) .and.
     .       isphion+isphiofft .eq. 1) then     # calc_fqp's condition
            do jx = 1, nxpt
               do is = 1, 2
                  if (is .eq. 1) then
                     ixpl = ixlb(jx)
                     isbnd = ixmnbcl
                  else
                     ixpl = ixrb(jx)
                     isbnd = ixmxbcl
                  endif
                  if (isbnd.eq.1 .and. ixpl.ge.xc-xlinc-1 .and.
     .                                 ixpl.le.xc+xrinc) then
                     do k = 1, 3
                        iy = yc - 2 + k
                        if (iy .ge. 0 .and. iy .le. ny+1) then
                           isplfo(k,is,jx) = 1
                           ixplfo(k,is,jx) = ixpl
                           iyplfo(k,is,jx) = iy
                           fqpplfo(k,is,jx) = fqp(ixpl,iy)
                           friceplfo(k,is,jx) = frice(ixpl,iy)
                           upeplfo(k,is,jx) = upe(ixpl,iy)
                           do ifld = 1, nfsp
                              friciplfo(k,is,jx,ifld) = frici(ixpl,iy,ifld)
                              upiplfo(k,is,jx,ifld) = upi(ixpl,iy,ifld)
                              uupplfo(k,is,jx,ifld) = uup(ixpl,iy,ifld)
                           enddo
                        endif
                     enddo
                  endif
               enddo
            enddo
         endif


      END SUBROUTINE jacobian_store_momentum

      SUBROUTINE jacobian_reset(xc, yc)
      IMPLICIT NONE
      Use(Selec)
      Use(Imprad)
      Use(Rhsides)
      Use(Jacobian_restore)
      Use(Conduc)
      Use(Comflo)
      Use(Cfric)
      Use(Compla)
      Use(Dim)
      Use(MCN_sources)
      Use(Lsode)
      Use(Comtra)
      Use(PNC_params)
      integer ix1, ifld, igsp, xc, yc, k, is, jx, ixpl, iy
c...  Finally, reset some source terms if this is a Jacobian evaluation
            ix1 = ixm1(xc,yc)
            if(isimpon.gt.0) pwrzec(xc,yc) = pradold
            pwrebkg(xc,yc) = pwrebkgold
            pwribkg(xc,yc) = pwribkgold
            erliz(xc,yc) = erlizold
            erlrc(xc,yc) = erlrcold
            eeli(xc,yc) = eeliold
            fqp(ix1,yc) = fqpom
            fqp(xc,yc) = fqpo
            frice(ix1,yc) = friceom
            frice(xc,yc) = friceo
            upe(ix1,yc) = upeom
            upe(xc,yc) = upeo
c ...       TODO: Make psordisold ifld-dependent?
            do ifld = 1, nfsp
               psordis(xc,yc,ifld) = psordisold(ifld)
               psorc(xc,yc,ifld) = psorold(ifld)
               psorxr(xc,yc,ifld) = psorxrold(ifld)
               frici(ix1,yc,ifld) = friciom(ifld)
               frici(xc,yc,ifld) = fricio(ifld)
               upi(ix1,yc,ifld) = upiom(ifld)
               upi(xc,yc,ifld) = upio(ifld)
               uup(ix1,yc,ifld) = uupom(ifld)
               uup(xc,yc,ifld) = uupo(ifld)
               nucxi(xc,yc,ifld) = nucxiold(ifld)
               nueli(xc,yc,ifld) = nueliold(ifld)
            enddo
            if (nfsp .lt. 2) psordis(xc,yc,2) = psordisold(2)
c ...       The plate faces stored by jacobian_store_momentum (T291)
            do jx = 1, nxptmx
               do is = 1, 2
                  do k = 1, 3
                     if (isplfo(k,is,jx) .eq. 1) then
                        ixpl = ixplfo(k,is,jx)
                        iy = iyplfo(k,is,jx)
                        fqp(ixpl,iy) = fqpplfo(k,is,jx)
                        frice(ixpl,iy) = friceplfo(k,is,jx)
                        upe(ixpl,iy) = upeplfo(k,is,jx)
                        do ifld = 1, nfsp
                           frici(ixpl,iy,ifld) = friciplfo(k,is,jx,ifld)
                           upi(ixpl,iy,ifld) = upiplfo(k,is,jx,ifld)
                           uup(ixpl,iy,ifld) = uupplfo(k,is,jx,ifld)
                        enddo
                        isplfo(k,is,jx) = 0
                     endif
                  enddo
               enddo
            enddo
            do igsp = 1, ngsp
               nucx(xc,yc,igsp) = nucxold(igsp)
               nurc(xc,yc,igsp) = nurcold(igsp)
               nuiz(xc,yc,igsp) = nuizold(igsp)
               nuelg(xc,yc,igsp) = nuelgold(igsp)
               nuix(xc,yc,igsp) = nuixold(igsp)
               psorgc(xc,yc,igsp) = psorgold(igsp)
               psorrgc(xc,yc,igsp) = psorrgold(igsp)
               psorcxgc(xc,yc,igsp) = psorcxgold(igsp)
            enddo

c ...   TODO: Don't know what this block is doing, and doing here...
      if (ismcnon .eq. 4) then # test a different fluid model in the preconditioner
         if (yl(neq+1) .gt. 0) then   # Precon eval
            parvis=parvis/pnc_cfparvis
            travis=travis/pnc_cftravis
            do ifld=1,nisp
              ni(:,:,ifld)=ni(:,:,ifld)/pnc_cfni(ifld)
              up(:,:,ifld)=up(:,:,ifld)/pnc_cfup(ifld)
            enddo
         endif
      end if #ismcnon


      END SUBROUTINE jacobian_reset


