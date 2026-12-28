; ModuleID = 'C:\Users\goodn\AppData\Local\Temp\opencode\bounty-cuda03\cuda-Crust\cuda-oxide\crates\rustc-codegen-cuda\examples\affine_i32\affine_i32.ll'
source_filename = "affine_i32"
target datalayout = "e-p:64:64:64-p3:32:32:32-i1:8:8-i8:8:8-i16:16:16-i32:32:32-i64:64:64-i128:128:128-f32:32:32-f64:64:64-f128:128:128-v16:16:16-v32:32:32-v64:64:64-v128:128:128-n16:32:64-a:8:8"
target triple = "nvptx64-nvidia-cuda"

@llvm.used = appending global [1 x ptr] [ptr @affine_i32], section "llvm.metadata"

; Function Attrs: cold noreturn nounwind memory(inaccessiblemem: write)
declare void @llvm.trap() #0

; Function Attrs: convergent nounwind memory(argmem: readwrite, inaccessiblemem: write)
define ptx_kernel void @affine_i32(ptr noalias nofree nonnull readonly align 4 captures(none) %v0, i64 %v1, ptr nofree writeonly captures(address_is_null) %v2, i64 %v3) #1 {
entry:
  %v2.i = tail call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x() #3
  %v3.i = tail call i32 @llvm.nvvm.read.ptx.sreg.ntid.x() #3
  %v4.i = tail call i32 @llvm.nvvm.read.ptx.sreg.tid.x() #3
  %v9.i = zext nneg i32 %v2.i to i64
  %v10.i = zext nneg i32 %v3.i to i64
  %v17.i = mul nuw nsw i64 %v9.i, %v10.i
  %v11.i = zext nneg i32 %v4.i to i64
  %v18.i = add nuw nsw i64 %v17.i, %v11.i
  %v4.i2 = tail call i32 @llvm.nvvm.read.ptx.sreg.ntid.y() #3
  %v6.i = tail call i32 @llvm.nvvm.read.ptx.sreg.nctaid.y() #3
  %v5.i = icmp eq i32 %v4.i2, 1
  %v7.i = icmp eq i32 %v6.i, 1
  %v8.not.not.i = and i1 %v5.i, %v7.i
  %v13.i = tail call i32 @llvm.nvvm.read.ptx.sreg.ntid.z() #3
  %v14.i = icmp eq i32 %v13.i, 1
  %v15.i = tail call i32 @llvm.nvvm.read.ptx.sreg.nctaid.z() #3
  %v16.i = icmp eq i32 %v15.i, 1
  %v17.i3 = and i1 %v14.i, %v16.i
  %.v18.i = and i1 %v8.not.not.i, %v17.i3
  %v22.i = select i1 %.v18.i, i64 %v18.i, i64 -1
  %v22 = icmp ult i64 %v22.i, %v3
  %or.cond.not = select i1 %.v18.i, i1 %v22, i1 false
  %v25 = getelementptr inbounds [4 x i8], ptr %v2, i64 %v22.i
  %v361 = icmp ne ptr %v2, null
  %v36 = select i1 %or.cond.not, i1 %v361, i1 false
  br i1 %v36, label %bb2, label %bb6

bb2:                                              ; preds = %entry
  %v15 = icmp ult i64 %v22.i, %v1
  br i1 %v15, label %bb4, label %bb14

bb4:                                              ; preds = %bb2
  %v17 = getelementptr inbounds [4 x i8], ptr %v0, i64 %v22.i
  %v18 = load i32, ptr %v17, align 4
  %v19 = mul i32 %v18, 3
  %v20 = add i32 %v19, 7
  store i32 %v20, ptr %v25, align 4
  br label %bb6

bb6:                                              ; preds = %entry, %bb4
  ret void

bb14:                                             ; preds = %bb2
  tail call void @llvm.trap() #3
  unreachable
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare noundef range(i32 0, 2147483647) i32 @llvm.nvvm.read.ptx.sreg.ctaid.x() #2

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare noundef range(i32 1, 1025) i32 @llvm.nvvm.read.ptx.sreg.ntid.x() #2

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare noundef range(i32 0, 1024) i32 @llvm.nvvm.read.ptx.sreg.tid.x() #2

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare noundef range(i32 1, 1025) i32 @llvm.nvvm.read.ptx.sreg.ntid.y() #2

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare noundef range(i32 1, 65536) i32 @llvm.nvvm.read.ptx.sreg.nctaid.y() #2

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare noundef range(i32 1, 65) i32 @llvm.nvvm.read.ptx.sreg.ntid.z() #2

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare noundef range(i32 1, 65536) i32 @llvm.nvvm.read.ptx.sreg.nctaid.z() #2

attributes #0 = { cold noreturn nounwind memory(inaccessiblemem: write) "target-cpu"="sm_86" }
attributes #1 = { convergent nounwind memory(argmem: readwrite, inaccessiblemem: write) "target-cpu"="sm_86" }
attributes #2 = { mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none) "target-cpu"="sm_86" }
attributes #3 = { convergent }
