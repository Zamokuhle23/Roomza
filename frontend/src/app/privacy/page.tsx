export default function PrivacyPage() {
  return (
    <div className="min-h-screen bg-alabaster-50 pt-28 pb-24">
      <div className="mx-auto max-w-3xl px-4 sm:px-6 space-y-6">
        <p className="text-xs font-semibold uppercase tracking-[0.28em] text-gold-600">Legal</p>
        <h1 className="font-serif text-4xl font-semibold text-navy-900">Privacy Policy</h1>
        <div className="rounded-3xl border border-navy-900/10 bg-white p-8 space-y-4 text-sm leading-relaxed text-navy-700">
          <p>
            ROOMZA collects guest contact information solely to process reservations,
            verify identity during booking lookup, and deliver suite access credentials.
          </p>
          <p>
            Access passwords are never published on public endpoints and are only disclosed
            to verified booking holders after administrative confirmation.
          </p>
        </div>
      </div>
    </div>
  );
}
