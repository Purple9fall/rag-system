"""Provider-reported token accounting. Never store prompts or thinking."""
class TrackedModel:
    def __init__(self,model,role):
        self.model,self.role=model,role
        self.usage={'calls':0,'input_tokens':0,'output_tokens':0,'total_tokens':0,'unreported_calls':0}
    def cost(self):
        import os
        prefix='AGENT_'+self.role.upper()+'_'
        rates=[os.getenv(prefix+k) for k in ('INPUT_USD_PER_MILLION','OUTPUT_USD_PER_MILLION')]
        if any(v is None or not v.strip() for v in rates):return None
        prices=[float(v) for v in rates]
        import math
        if any(not math.isfinite(v) or v<0 for v in prices):raise ValueError('Invalid token price')
        return (self.usage['input_tokens']*prices[0]+self.usage['output_tokens']*prices[1])/1e6

    def __getattr__(self,name):return getattr(self.model,name)
    def record(self,message):
        self.usage['calls']+=1
        usage=getattr(message,'usage_metadata',None) or {}
        if not usage:
            raw=getattr(message,'response_metadata',{}).get('token_usage',{})
            usage={'input_tokens':raw.get('prompt_tokens',0),'output_tokens':raw.get('completion_tokens',0),'total_tokens':raw.get('total_tokens',0)} if raw else {}
        if not usage:self.usage['unreported_calls']+=1
        if usage and not usage.get('total_tokens'):
            usage={**usage,'total_tokens':(usage.get('input_tokens',0) or 0)+(usage.get('output_tokens',0) or 0)}
        for k in ('input_tokens','output_tokens','total_tokens'):self.usage[k]+=usage.get(k,0) or 0
    def invoke(self,*a,**kw):
        message=self.model.invoke(*a,**kw);self.record(message);return message
    def stream(self,*a,**kw):
        combined=None
        try:
            for chunk in self.model.stream(*a,**kw):
                combined=chunk if combined is None else combined+chunk
                yield chunk
        finally:
            if combined is not None:self.record(combined)
