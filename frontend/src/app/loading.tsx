export default function Loading() {
  return (
    <div className="min-h-screen bg-alabaster-50 flex items-center justify-center pt-20">
      <div className="flex flex-col items-center gap-4">
        <div className="h-12 w-12 rounded-2xl border border-gold-400/40 bg-navy-900 flex items-center justify-center animate-pulse">
          <div className="h-5 w-5 rotate-45 border-2 border-gold-400" />
        </div>
        <p className="text-xs font-semibold uppercase tracking-[0.28em] text-navy-700">
          Preparing Suite Experience
        </p>
      </div>
    </div>
  );
}
