def chartjs(labels, **series):
    return {"labels": list(labels), "datasets": [{"label": k, "data": [float(v) for v in vals]} for k, vals in series.items()]}
