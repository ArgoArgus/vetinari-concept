/** Codes that mean the page isn't set up for this widget: shown as such, and explained once in the console. */
export const SETUP_CODES: Record<string, { title: string; hint: string | null }> = {
  bad_key: {title: "Unknown embed key", hint: "check the key in embed.js?key=…"},
  forbidden_origin: {title: "Not allowed on this site", hint: "an admin adds this page's origin: task ctl -- add-embed <name> --origin <origin>"},
  widget_not_allowed: {title: "Not allowed for this embed key", hint: "an admin adds it: task ctl -- add-embed <name> --widget <widget>"},
  unknown_widget: {title: "No such widget", hint: "check the name attribute; the gallery lists them"},
  widget_not_granted: {title: "Not available for this customer", hint: "the tenant isn't granted this widget"},
  token_required: {title: "Needs a tenant token", hint: "add data-token-url to the script tag, or call PgWidget.setTokenProvider"},
  token_unavailable: {title: "No tenant token", hint: "the page's token URL or provider failed; pg-widget:token-error says why"},
  token_expired: {title: "Tenant token expired", hint: null},
  bad_token: {title: "Tenant token not valid", hint: null},
};

/** Console notes already given (once per page). */
export const WARNED = new Set<string>();
