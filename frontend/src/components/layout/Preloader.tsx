"use client";

import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useState } from "react";

export function Preloader() {
  const [visible, setVisible] = useState(true);

  useEffect(() => {
    const seen = sessionStorage.getItem("roomza_intro_seen");
    if (seen) {
      setVisible(false);
      return;
    }
    const timer = setTimeout(() => {
      setVisible(false);
      sessionStorage.setItem("roomza_intro_seen", "1");
    }, 1100);
    return () => clearTimeout(timer);
  }, []);

  return (
    <AnimatePresence>
      {visible && (
        <motion.div
          initial={{ opacity: 1 }}
          exit={{ opacity: 0, transition: { duration: 0.55, ease: [0.22, 1, 0.36, 1] } }}
          className="fixed inset-0 z-[100] flex flex-col items-center justify-center bg-navy-950 text-white"
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.92, y: 10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            transition={{ duration: 0.5, ease: "easeOut" }}
            className="flex flex-col items-center gap-4"
          >
            <div className="relative flex h-16 w-16 items-center justify-center rounded-2xl border border-gold-400/40 bg-navy-800/80 shadow-goldGlow">
              <div className="h-7 w-7 rotate-45 border-2 border-gold-400" />
              <div className="absolute h-2.5 w-2.5 rounded-full bg-gold-300" />
            </div>
            <div className="text-center">
              <p className="font-serif text-3xl tracking-[0.35em] text-white">ROOMZA</p>
              <p className="mt-1 text-xs uppercase tracking-[0.32em] text-gold-300/80">
                Your Space. Your Time.
              </p>
            </div>
            <div className="mt-3 h-0.5 w-44 overflow-hidden rounded-full bg-white/10">
              <motion.div
                initial={{ x: "-100%" }}
                animate={{ x: "0%" }}
                transition={{ duration: 0.9, ease: [0.22, 1, 0.36, 1] }}
                className="h-full w-full bg-gradient-to-r from-gold-500 via-gold-300 to-gold-500"
              />
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
