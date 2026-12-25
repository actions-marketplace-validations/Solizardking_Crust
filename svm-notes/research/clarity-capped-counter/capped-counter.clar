;; Educational counter, not a token or custody contract.
(define-constant MAX_U64 u18446744073709551615)
(define-data-var cap uint u100)
(define-data-var saved uint u0)
(define-public (save (amount uint))
  (begin
    (asserts! (<= amount MAX_U64) (err u1))
    (asserts! (<= amount (- (var-get cap) (var-get saved))) (err u1))
    (ok (var-set saved (+ (var-get saved) amount)))))
