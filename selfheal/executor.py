from datetime import UTC

from .config import DRY_RUN, KUBE_CONTEXT, MAX_REPLICAS, NAMESPACE, TARGET_DEPLOYMENT


def apps_api():
    from kubernetes import client, config
    try:
        config.load_kube_config(context=KUBE_CONTEXT)
    except config.ConfigException:
        config.load_incluster_config()
    return client.AppsV1Api()


def _is_routine(line: str) -> bool:
    """Probe, scrape and successful request lines hide the actual error."""
    return any(path in line for path in ("GET /health", "GET /metrics")) or line.endswith('200 OK')


def recent_logs(limit: int = 20, since_seconds: int = 60) -> list[str]:
    """Read a small, bounded log tail from the allowlisted demo-app pods."""
    from kubernetes import client, config
    from kubernetes.client.exceptions import ApiException
    try:
        try:
            config.load_kube_config(context=KUBE_CONTEXT)
        except config.ConfigException:
            config.load_incluster_config()
        core = client.CoreV1Api()
        pods = core.list_namespaced_pod(NAMESPACE, label_selector="app=demo-app", limit=4).items
        lines: list[str] = []
        for pod in pods:
            if not pod.metadata or not pod.metadata.name or pod.metadata.deletion_timestamp:
                continue
            text = core.read_namespaced_pod_log(
                pod.metadata.name, NAMESPACE, container="app", tail_lines=400, since_seconds=since_seconds,
                timestamps=True,
            )
            lines.extend(line[:300] for line in text.splitlines() if line.strip() and not _is_routine(line))
        return lines[-max(1, min(limit, 20)):]
    except (ApiException, config.ConfigException, OSError, ValueError):
        # Logs are supporting evidence; lack of RBAC or a local cluster must not
        # prevent metrics-based diagnosis and policy evaluation.
        return []


def pod_statuses(limit: int = 4) -> list[dict]:
    """Inspect container waiting/termination reasons (OOMKilled, CrashLoopBackOff, ImagePullBackOff)."""
    from kubernetes import client, config
    from kubernetes.client.exceptions import ApiException

    notable_waiting = {"CrashLoopBackOff", "ImagePullBackOff", "ErrImagePull", "CreateContainerConfigError"}
    notable_terminated = {"OOMKilled", "Error"}
    try:
        try:
            config.load_kube_config(context=KUBE_CONTEXT)
        except config.ConfigException:
            config.load_incluster_config()
        core = client.CoreV1Api()
        pods = core.list_namespaced_pod(NAMESPACE, label_selector="app=demo-app", limit=limit).items
        findings: list[dict] = []
        for pod in pods:
            pod_name = getattr(getattr(pod, "metadata", None), "name", None) or "unknown"
            statuses = getattr(getattr(pod, "status", None), "container_statuses", None) or []
            for cs in statuses:
                restarts = int(getattr(cs, "restart_count", 0) or 0)
                state = getattr(cs, "state", None)
                waiting = getattr(state, "waiting", None) if state else None
                if waiting and getattr(waiting, "reason", None) in notable_waiting:
                    findings.append({
                        "pod": pod_name,
                        "container": cs.name,
                        "state": "waiting",
                        "reason": waiting.reason,
                        "exit_code": None,
                        "restarts": restarts,
                    })
                    continue
                for kind, term in (
                    ("terminated", getattr(state, "terminated", None) if state else None),
                    ("last_terminated", getattr(getattr(cs, "last_state", None), "terminated", None)),
                ):
                    if not term:
                        continue
                    reason = getattr(term, "reason", None)
                    exit_code = getattr(term, "exit_code", None)
                    if reason in notable_terminated or (exit_code is not None and exit_code != 0):
                        findings.append({
                            "pod": pod_name,
                            "container": cs.name,
                            "state": kind,
                            "reason": reason or f"ExitCode{exit_code}",
                            "exit_code": exit_code,
                            "restarts": restarts,
                        })
                        break
        return findings[:limit]
    except (ApiException, config.ConfigException, OSError, ValueError):
        return []

def current_replicas() -> int:
    return apps_api().read_namespaced_deployment("demo-app", NAMESPACE).spec.replicas or 0


def execute(action: str, target: str = TARGET_DEPLOYMENT, replicas: int = 2, scale_down: bool = False):
    if target != TARGET_DEPLOYMENT or target != "demo-app" or NAMESPACE != "default":
        raise ValueError("Target or namespace is outside the configured hard allowlist")
    if action not in {"restart", "scale", "rollback"}:
        raise ValueError(f"Action is not executable: {action}")
    if action == "scale" and not (1 <= replicas <= MAX_REPLICAS):
        raise ValueError(f"Replica count must be between 1 and {MAX_REPLICAS}")
    if DRY_RUN:
        return {"dry_run": True, "action": action, "target": target, "namespace": NAMESPACE}
    if action == "rollback":
        from .release import mark_rolled_back, read_state, set_image
        image = read_state().get("known_good_image")
        if not image:
            raise ValueError("No known good image to roll back to")
        withdrawn = read_state().get("current_image")
        set_image(image)
        mark_rolled_back(image)
        return {"dry_run": False, "action": action, "target": target, "namespace": NAMESPACE, "image": image,
                "rolled_back_from": withdrawn}
    api = apps_api()
    if action == "restart":
        from datetime import datetime
        body = {"spec": {"template": {"metadata": {"annotations": {"selfheal/restartedAt": datetime.now(UTC).isoformat()}}}}}
        api.patch_namespaced_deployment(target, NAMESPACE, body)
    elif action == "scale":
        deployment = api.read_namespaced_deployment(target, NAMESPACE)
        current = deployment.spec.replicas or 0
        if replicas == current:
            raise ValueError("No-op replica changes are disabled")
        if replicas < current and not (scale_down and replicas == 1):
            raise ValueError("Scale-down is allowed only to one pod, when the policy has permitted it")
        if replicas > current and (current >= MAX_REPLICAS or replicas > MAX_REPLICAS):
            raise ValueError(f"Replica count must remain at or below {MAX_REPLICAS}")
        api.patch_namespaced_deployment_scale(target, NAMESPACE, {"spec": {"replicas": replicas}})
    return {"dry_run": False, "action": action, "target": target, "namespace": NAMESPACE, "replicas": replicas if action == "scale" else None,
            **({"scale_down": True} if scale_down else {})}
