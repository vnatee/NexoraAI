import { ImgHTMLAttributes, useEffect, useState } from "react";

import fallbackLogo from "../../../public/insight_sphere_new.png";
import { getSystemBranding } from "../../api/api";


export function SystemLogo(props: ImgHTMLAttributes<HTMLImageElement>) {
    const [source, setSource] = useState(fallbackLogo);

    useEffect(() => {
        let active = true;
        const load = () => getSystemBranding()
            .then(settings => active && setSource(settings.logo_url || fallbackLogo))
            .catch(() => active && setSource(fallbackLogo));
        void load();
        window.addEventListener("insightsphere-branding-changed", load);
        return () => {
            active = false;
            window.removeEventListener("insightsphere-branding-changed", load);
        };
    }, []);

    return <img {...props} src={source} onError={event => {
        event.currentTarget.src = fallbackLogo;
        props.onError?.(event);
    }} />;
}
