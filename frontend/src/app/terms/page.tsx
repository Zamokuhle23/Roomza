export default function TermsPage() {
  return (
    <div className="min-h-screen bg-alabaster-50 pt-28 pb-24">
      <div className="mx-auto max-w-3xl px-4 sm:px-6 space-y-6">
        <p className="text-xs font-semibold uppercase tracking-[0.28em] text-gold-600">Legal</p>
        <h1 className="font-serif text-4xl font-semibold text-navy-900">Terms of Stay</h1>
        <div className="rounded-3xl border border-navy-900/10 bg-white p-8 space-y-4 text-sm leading-relaxed text-navy-700">
          <p>
            ROOMZA provides private hourly and overnight short-stay accommodation across
            designated suites in Eswatini. Reservations are bound to the confirmed check-in and
            check-out window shown on your digital pass.
          </p>
          <p>
            Access passwords are strictly personal to the registered guest and automatically
            expire after check-out. Maximum guest capacities apply per suite. Smoking inside
            suites and unauthorized events are prohibited.
          </p>
        </div>
      </div>
    </div>
  );
}
