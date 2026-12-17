{{/*
Shared templates for the playground's charts. Every chart depends on this one
(file://../vetinari-lib) and has the `global` values below.

global:
  domain: playground.localhost   every UI is https://<name>.<domain>
  images: {ops: ..., notebook: ..., ...}   full image references (Tilt or Helmsman set them)
*/}}

{{/* Labels on every object. */}}
{{- define "vetinari.labels" -}}
app.kubernetes.io/part-of: vetinari
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
{{- end -}}

{{/* The domain, e.g. playground.localhost. */}}
{{- define "vetinari.domain" -}}
{{- required "global.domain is required" .Values.global.domain -}}
{{- end -}}

{{/* https://<name>.<domain>: (dict "ctx" $ "host" "auth") */}}
{{- define "vetinari.url" -}}
https://{{ .host }}.{{ include "vetinari.domain" .ctx }}
{{- end -}}

{{/* An in-cluster service address: (dict "ctx" $ "svc" "openbao" "port" 8200) */}}
{{- define "vetinari.svc" -}}
http://{{ .svc }}.{{ .ctx.Release.Namespace }}.svc:{{ .port }}
{{- end -}}

{{/* A full image reference from global.images: (dict "ctx" $ "name" "ops") */}}
{{- define "vetinari.image" -}}
{{- $img := index .ctx.Values.global.images .name -}}
{{- required (printf "global.images.%s is required" .name) $img -}}
{{- end -}}

{{/*
The environment every setup job and the ops tools share.
*/}}
{{- define "vetinari.opsEnv" -}}
- {name: PLAYGROUND_DOMAIN, value: {{ include "vetinari.domain" . | quote }}}
- {name: PLAYGROUND_NAMESPACE, value: {{ .Release.Namespace | quote }}}
- {name: PLAYGROUND_CA, value: /etc/playground-ca/ca.crt}
- {name: SSL_CERT_FILE, value: /etc/playground-ca/ca-bundle.crt}
- {name: REQUESTS_CA_BUNDLE, value: /etc/playground-ca/ca-bundle.crt}
- {name: HOME, value: /tmp}
{{- end -}}

{{/*
The chart's setup scripts (files/scripts/*) as a ConfigMap, mounted into its
setup jobs at /scripts.
*/}}
{{- define "vetinari.scripts" -}}
apiVersion: v1
kind: ConfigMap
metadata:
  name: {{ .Chart.Name }}-scripts
  labels:
    {{- include "vetinari.labels" . | nindent 4 }}
  annotations:
    # A hook itself, made before the chart's pre-install steps (which run
    # before its other objects exist) and kept for its post-install steps.
    helm.sh/hook: pre-install,pre-upgrade
    helm.sh/hook-weight: "-100"
    helm.sh/hook-delete-policy: before-hook-creation
data:
{{- range $path, $_ := .Files.Glob "files/scripts/*" }}
  {{ base $path }}: |-
{{ $.Files.Get $path | indent 4 }}
{{- end }}
{{- end -}}

{{/*
A setup step: a Job from the ops image that runs one of the chart's scripts
after every install and upgrade ("when" "pre": before, for secrets the chart's
own pods need). Helm waits for each; steps run in weight order. Every script
is idempotent, waits for what it needs, and so can run again.

Install the charts without --wait: Helm would then wait for every object to
be ready before the post-install steps, and some only become ready through
them (an ExternalSecret whose entry a step writes).

  (dict "ctx" $ "name" "keycloak-config" "script" "keycloak-config.sh" "weight" 10
        "args" (list ...) "env" (list (dict "name" "X" "value" "y")) "files" (list "realm.json")
        "secretEnv" (list (dict "name" "X" "secret" "s" "key" "k")))

"files": ConfigMaps of the chart's own files to mount at /files (from vetinari.files).
*/}}
{{- define "vetinari.setupJob" -}}
{{- $ctx := .ctx -}}
apiVersion: batch/v1
kind: Job
metadata:
  name: {{ .name }}
  labels:
    {{- include "vetinari.labels" $ctx | nindent 4 }}
    app.kubernetes.io/name: vetinari-ops
    app.kubernetes.io/component: {{ .name }}
  annotations:
    helm.sh/hook: {{ if eq (.when | default "post") "pre" }}pre-install,pre-upgrade{{ else }}post-install,post-upgrade{{ end }}
    helm.sh/hook-weight: {{ .weight | default 0 | quote }}
    # Kept after it runs (its log is the step's log) until the next run replaces it.
    helm.sh/hook-delete-policy: before-hook-creation
spec:
  backoffLimit: {{ .backoffLimit | default 4 }}
  activeDeadlineSeconds: {{ .deadline | default 1800 }}
  template:
    {{- include "vetinari.opsPod" . | nindent 4 }}
{{- end -}}

{{/*
The pod of an ops step (a setup Job's, or a CronJob's): the ops image running one of the chart's scripts as
vetinari-ops. Takes the setupJob's dict (name, script, args, env, secretEnv, files, caOptional).
*/}}
{{- define "vetinari.opsPod" -}}
{{- $ctx := .ctx -}}
metadata:
  labels:
    app.kubernetes.io/part-of: vetinari
    app.kubernetes.io/name: vetinari-ops
    app.kubernetes.io/component: {{ .name }}
spec:
  serviceAccountName: vetinari-ops
  restartPolicy: Never
  securityContext:
    runAsNonRoot: true
    runAsUser: 1000
    runAsGroup: 1000
    seccompProfile: {type: RuntimeDefault}
  containers:
    - name: run
      image: {{ include "vetinari.image" (dict "ctx" $ctx "name" "ops") }}
      imagePullPolicy: IfNotPresent
      command: [bash, /scripts/{{ .script }}{{ range .args }}, {{ . | quote }}{{ end }}]
      securityContext:
        allowPrivilegeEscalation: false
        capabilities: {drop: [ALL]}
      env:
        {{- include "vetinari.opsEnv" $ctx | nindent 8 }}
        {{- range .env }}
        - {name: {{ .name }}, value: {{ .value | quote }}}
        {{- end }}
        {{- range .secretEnv }}
        - name: {{ .name }}
          valueFrom: {secretKeyRef: {name: {{ .secret }}, key: {{ .key }}{{ if .optional }}, optional: true{{ end }}}}
        {{- end }}
      resources:
        requests: {cpu: 20m, memory: 64Mi}
        limits: {memory: 512Mi}
      volumeMounts:
        - {name: scripts, mountPath: /scripts, readOnly: true}
        - {name: playground-ca, mountPath: /etc/playground-ca, readOnly: true}
        {{- if .files }}
        - {name: files, mountPath: /files, readOnly: true}
        {{- end }}
  volumes:
    - name: scripts
      configMap: {name: {{ $ctx.Chart.Name }}-scripts}
    - name: playground-ca
      configMap: {name: playground-ca, optional: {{ .caOptional | default false }}}
    {{- if .files }}
    - name: files
      configMap: {name: {{ $ctx.Chart.Name }}-files}
    {{- end }}
{{- end -}}

{{/*
A recurring ops step: a CronJob running one of the chart's scripts in the ops pod (vetinari.opsPod), one at a
time, keeping the last run's pod for its log. (dict "ctx" $ "name" "x" "script" "x.sh" "schedule" "<cron schedule>")
*/}}
{{- define "vetinari.opsCronJob" -}}
apiVersion: batch/v1
kind: CronJob
metadata:
  name: {{ .name }}
  labels:
    {{- include "vetinari.labels" .ctx | nindent 4 }}
    app.kubernetes.io/name: vetinari-ops
    app.kubernetes.io/component: {{ .name }}
spec:
  schedule: {{ .schedule | quote }}
  concurrencyPolicy: Forbid
  startingDeadlineSeconds: 300
  successfulJobsHistoryLimit: 1
  failedJobsHistoryLimit: 1
  jobTemplate:
    spec:
      backoffLimit: 0
      activeDeadlineSeconds: {{ .deadline | default 600 }}
      ttlSecondsAfterFinished: 3600
      template:
        {{- include "vetinari.opsPod" . | nindent 8 }}
{{- end -}}


{{/*
The chart's other files (files/config/**) as the ConfigMap <chart>-files,
mounted into setup jobs at /files (sub/dir/f.json becomes sub__dir__f.json).
Written for playground.localhost: "playground.localhost" in them becomes the
domain (plain replacement, not tpl: some hold {{ }} of their own).
*/}}
{{- define "vetinari.files" -}}
apiVersion: v1
kind: ConfigMap
metadata:
  name: {{ .Chart.Name }}-files
  labels:
    {{- include "vetinari.labels" . | nindent 4 }}
  annotations:
    # A hook itself, made before the chart's pre-install steps (which run
    # before its other objects exist) and kept for its post-install steps.
    helm.sh/hook: pre-install,pre-upgrade
    helm.sh/hook-weight: "-100"
    helm.sh/hook-delete-policy: before-hook-creation
data:
{{- range $path, $_ := .Files.Glob "files/config/**" }}
  {{ $path | trimPrefix "files/config/" | replace "/" "__" }}: |-
{{ include "vetinari.file" (dict "ctx" $ "path" $path) | indent 4 }}
{{- end }}
{{- end -}}

{{/*
One of the chart's files with the domain in place of playground.localhost:
(dict "ctx" $ "path" "files/site/index.html")
*/}}
{{- define "vetinari.file" -}}
{{- .ctx.Files.Get .path | replace "playground.localhost" (include "vetinari.domain" .ctx) -}}
{{- end -}}

{{/*
ConfigMap data from a folder of the chart's files (domain replaced), e.g. a
site's pages: (dict "ctx" $ "glob" "files/site/*")
*/}}
{{- define "vetinari.folderData" -}}
{{- range $path, $_ := .ctx.Files.Glob .glob }}
{{ base $path }}: |-
{{ include "vetinari.file" (dict "ctx" $.ctx "path" $path) | indent 2 }}
{{- end }}
{{- end -}}

{{/* A checksum of a folder of the chart's files (pod annotation, restarts on change). */}}
{{- define "vetinari.folderHash" -}}
{{- include "vetinari.folderData" . | sha256sum | trunc 16 -}}
{{- end -}}

{{/*
envFrom for pods that need the domain and namespace (PLAYGROUND_DOMAIN,
PLAYGROUND_NAMESPACE), from the ConfigMap vetinari-settings (vetinari-base).
Upstream charts' pods use the same ConfigMap through their own env settings.
*/}}
{{- define "vetinari.settingsEnvFrom" -}}
- configMapRef: {name: vetinari-settings}
{{- end -}}
