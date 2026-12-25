// One icon family: 24px grid, 1.75 stroke, round caps. Decorative by default (aria-hidden);
// controls that use them carry their own accessible name.
import type { SVGProps } from "react";

function Svg(props: SVGProps<SVGSVGElement>) {
  return <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.75}
              strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false" {...props} />;
}
export const CloseIcon = () => <Svg><path d="M6 6l12 12M18 6L6 18" /></Svg>;
export const RenewIcon = () => <Svg><path d="M20 12a8 8 0 1 1-2.34-5.66" /><path d="M20 4v4.5h-4.5" /></Svg>;
export const CheckIcon = () => <Svg><path d="M5 12.5l4.5 4.5L19 7.5" /></Svg>;
export const AlertIcon = () => <Svg><circle cx="12" cy="12" r="9" /><path d="M12 7.5v5.5M12 16.5v.01" /></Svg>;
export const InfoIcon = () => <Svg><circle cx="12" cy="12" r="9" /><path d="M12 11v5.5M12 7.5v.01" /></Svg>;
export const PlusIcon = () => <Svg><path d="M12 5v14M5 12h14" /></Svg>;
export const SendIcon = () => <Svg><path d="M12 19V5.5M6 11l6-6 6 6" /></Svg>;
export const ArrowIcon = () => <Svg><path d="M5 12h13.5M13 6.5l5.5 5.5-5.5 5.5" /></Svg>;
export const LockIcon = () => <Svg><rect x="5" y="10.5" width="14" height="10" rx="2" /><path d="M8.5 10.5V7.5a3.5 3.5 0 0 1 7 0v3" /></Svg>;
export const SimIcon = () => <Svg><path d="M6 5a2 2 0 0 1 2-2h6l4 4v12a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2z" /><path d="M9.5 12h5v5h-5z" /></Svg>;
export const BackIcon = () => <Svg><path d="M19 12H5.5M11 6.5L5.5 12l5.5 5.5" /></Svg>;
export const ChevronIcon = () => <Svg><path d="M9.5 6l6 6-6 6" /></Svg>;
export const LogoutIcon = () => <Svg><path d="M10 4H6a1.5 1.5 0 0 0-1.5 1.5v13A1.5 1.5 0 0 0 6 20h4M10.5 12H20M16 8l4 4-4 4" /></Svg>;
export const OverviewIcon = () => <Svg><rect x="4" y="4" width="7" height="7" rx="1.8" /><rect x="13" y="4" width="7" height="7" rx="1.8" /><rect x="4" y="13" width="7" height="7" rx="1.8" /><rect x="13" y="13" width="7" height="7" rx="1.8" /></Svg>;
export const ChatIcon = () => <Svg><path d="M5 5h14a1.5 1.5 0 0 1 1.5 1.5v9A1.5 1.5 0 0 1 19 17h-7l-4.5 3.5V17H5a1.5 1.5 0 0 1-1.5-1.5v-9A1.5 1.5 0 0 1 5 5z" /><path d="M8 9.5h8M8 12.8h5" /></Svg>;
export const ReceiptIcon = () => <Svg><path d="M6 3.5h12v17l-2.4-1.6L13.2 20.5 12 19.6l-1.2.9-2.4-1.6L6 20.5z" /><path d="M9.2 8.5h5.6M9.2 12.2h5.6" /></Svg>;
export const ShieldIcon = () => <Svg><path d="M12 3.5l7 2.6v5.4c0 4.3-2.9 7.6-7 9-4.1-1.4-7-4.7-7-9V6.1z" /><path d="M9 12l2.2 2.2L15.2 10" /></Svg>;
export const HeadsetIcon = () => <Svg><path d="M4.5 14v-2a7.5 7.5 0 0 1 15 0v2" /><rect x="3.5" y="13" width="4" height="6" rx="1.6" /><rect x="16.5" y="13" width="4" height="6" rx="1.6" /><path d="M18.5 19c0 1.4-1.6 2-4 2" /></Svg>;
export const DownloadIcon = () => <Svg><path d="M12 4v11M7 10.5l5 5 5-5M5 20h14" /></Svg>;

const TOPICS = {
  price: <><path d="M4 12.5V5a1 1 0 0 1 1-1h7.5L20 11.5 12.5 19z" /><path d="M8.5 8.5v.01" /></>,
  data: <><path d="M5 12a10 10 0 0 1 14 0M8 15.2a5.7 5.7 0 0 1 8 0M2.5 8.6a14 14 0 0 1 19 0" /><path d="M12 18.8v.01" /></>,
  line: <><rect x="7" y="3" width="10" height="18" rx="2.2" /><path d="M10.5 17.8h3" /><path d="M10 8l4 4M14 8l-4 4" /></>,
  roaming: <><circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3c2.6 2.6 3.8 5.6 3.8 9s-1.2 6.4-3.8 9c-2.6-2.6-3.8-5.6-3.8-9S9.4 5.6 12 3z" /></>,
};
export type Topic = keyof typeof TOPICS;
export const TopicIcon = ({ topic }: { topic: Topic }) => <Svg>{TOPICS[topic]}</Svg>;
