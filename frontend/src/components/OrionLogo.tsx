/** ORION's logo — ONE bold mark used everywhere (sidebar, Auth,
 *  Onboarding, password pages, favicon, README).
 *
 *  A deep-violet gradient badge holding Orion's Belt: three bold white
 *  stars on a rising diagonal, wrapped by a subtle orbit arc. Bold and
 *  simple on purpose — it stays recognisable at 16px (browser tab) and
 *  looks just as good large on the login page. The component renders the
 *  single file frontend/public/orion-logo.svg, so the in-app mark and the
 *  favicon can never drift apart again. */
export default function OrionLogo({ size = 40, className = '' }: { size?: number; className?: string }) {
  return (
    <img
      src="/orion-logo.svg"
      width={size}
      height={size}
      alt="ORION logo"
      className={className}
    />
  );
}
