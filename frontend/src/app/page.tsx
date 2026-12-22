import { FeaturedSuitesSection } from "@/components/home/FeaturedSuitesSection";
import { HeroSection } from "@/components/home/HeroSection";
import { HowItWorksSection } from "@/components/home/HowItWorksSection";
import { LocationsSection } from "@/components/home/LocationsSection";
import { WhyRoomzaSection } from "@/components/home/WhyRoomzaSection";
import { roomzaApi } from "@/lib/api";
import type { Location, Property } from "@/types/roomza";

export const dynamic = "force-dynamic";

export default async function HomePage() {
  let locations: Location[] = [];
  let properties: Property[] = [];

  try {
    [locations, properties] = await Promise.all([
      roomzaApi.getLocations(),
      roomzaApi.getProperties(),
    ]);
  } catch {
    // Graceful empty state if backend is offline during static build
  }

  const featured = properties.filter((p) => p.featured);
  const displayedSuites = (featured.length > 0 ? featured : properties).slice(0, 3);

  return (
    <>
      <HeroSection locations={locations} />
      <HowItWorksSection />
      <FeaturedSuitesSection properties={displayedSuites} />
      <WhyRoomzaSection />
      <LocationsSection locations={locations} />
    </>
  );
}
