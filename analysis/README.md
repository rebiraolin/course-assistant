# Data analysis

`usage_analysis.ipynb` analyses how the assistant is used: questions by topic,
by day and by hour, tool usage and answer ratings.

**The data is made up**, because the assignment asks for synthetic data. It has
the format of our real events (`contracts/asyncapi.yaml`).

The notebook with its results: https://colab.research.google.com/drive/13LCL0szcLRFm56TeWwrKfC7-RBHqAZ40

## Run it in Google Colab

1. Open https://colab.research.google.com and choose **Upload**.
2. Select `usage_analysis.ipynb`.
3. Choose **Runtime > Run all**. When it asks for a file, select
   `data/usage_events.jsonl`.

## Create the data again

```
python make_usage_data.py
```

It gives the same data every time.
